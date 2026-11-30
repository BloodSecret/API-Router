from __future__ import annotations

import json
import os
import shutil
import threading
import time
from datetime import datetime
from pathlib import Path

from app.core.models import (
    MODEL_CAPABILITY_LABELS,
    RouteItem,
    RouterSettings,
    infer_model_capability,
)


class CompatibilityError(ValueError):
    pass


def atomic_write_text(path: Path, text: str) -> None:
    """Пишет файл через временный файл и os.replace, не оставляя половину JSON/YAML."""
    path.parent.mkdir(parents=True, exist_ok=True)
    suffix = f".{os.getpid()}.{threading.get_ident()}.{time.time_ns()}.tmp"
    temp_path = path.with_name(f".{path.name}{suffix}")
    try:
        with temp_path.open("w", encoding="utf-8", newline="") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_path, path)
    finally:
        try:
            temp_path.unlink(missing_ok=True)
        except OSError:
            pass


def yaml_quote(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


class RouterStorage:
    def __init__(self, root_dir: Path) -> None:
        self.root = Path(root_dir).resolve()
        self.routes_file = self.root / "routes.json"
        self.settings_file = self.root / "settings.json"
        self.config_file = self.root / "config.yaml"
        self.backups_dir = self.root / "backups"

    def load_routes(self) -> list[RouteItem]:
        if not self.routes_file.exists():
            return []
        try:
            raw = json.loads(self.routes_file.read_text(encoding="utf-8"))
            if not isinstance(raw, list):
                raise ValueError("routes.json должен содержать список.")
            return [RouteItem.from_dict(item) for item in raw]
        except Exception as exc:
            raise RuntimeError(f"Не удалось прочитать {self.routes_file.name}: {exc}") from exc

    def save_routes(self, routes: list[RouteItem]) -> None:
        self._backup_file(self.routes_file)
        payload = [item.to_dict() for item in routes]
        atomic_write_text(
            self.routes_file,
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        )

    def load_settings(self) -> RouterSettings:
        if not self.settings_file.exists():
            return RouterSettings()
        try:
            raw = json.loads(self.settings_file.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                return RouterSettings()
            return RouterSettings.from_dict(raw)
        except Exception as exc:
            raise RuntimeError(f"Не удалось прочитать {self.settings_file.name}: {exc}") from exc

    def save_settings(self, settings: RouterSettings) -> None:
        self._backup_file(self.settings_file)
        atomic_write_text(
            self.settings_file,
            json.dumps(settings.to_dict(), ensure_ascii=False, indent=2) + "\n",
        )

    def resolve_active_routes(
        self, routes: list[RouteItem], settings: RouterSettings
    ) -> list[RouteItem]:
        """Возвращает включённые подключения с учётом ручного выбора.

        Если ручной маршрут отключён или удалён, это ошибка конфигурации,
        а не повод молча вернуться к балансировке по всем подключениям.
        """
        active = [item for item in routes if item.enabled]
        manual_env = (settings.manual_route_env or "").strip()
        if not manual_env:
            return active
        manual = [item for item in active if item.env_name == manual_env]
        if not manual:
            raise RuntimeError(
                f"Ручной маршрут {manual_env} отключён или удалён. "
                "Выберите другое подключение на странице Routing."
            )
        return manual

    def next_env_name(self, routes: list[RouteItem]) -> str:
        used = {item.env_name for item in routes}
        index = 1
        while True:
            candidate = f"ROUTE_KEY_{index:04d}"
            if candidate not in used:
                return candidate
            index += 1

    def validate_group_compatibility(
        self,
        routes: list[RouteItem],
        candidate_alias: str,
        candidate_model: str,
        ignore_env_name: str = "",
    ) -> None:
        alias = candidate_alias.strip() or "unified"
        new_cap = infer_model_capability(candidate_model)
        for item in routes:
            if ignore_env_name and item.env_name == ignore_env_name:
                continue
            if item.model_alias == alias:
                existing_cap = item.capability or infer_model_capability(item.litellm_model)
                if existing_cap != new_cap:
                    new_label = MODEL_CAPABILITY_LABELS.get(new_cap, new_cap)
                    old_label = MODEL_CAPABILITY_LABELS.get(existing_cap, existing_cap)
                    raise CompatibilityError(
                        f"Нельзя смешивать несовместимые модели в группе «{alias}»: "
                        f"новая модель ({new_label}) несовместима с уже добавленной ({old_label}). "
                        f"Укажите другой алиас/группу."
                    )

    def write_config(self, routes: list[RouteItem], settings: RouterSettings) -> Path | None:
        backup_path = self._backup_file(self.config_file)

        active_routes = self.resolve_active_routes(routes, settings)

        if not active_routes:
            atomic_write_text(
                self.config_file,
                "# Нет активных подключений. Добавьте или включите хотя бы один API-ключ.\n"
                "model_list: []\n",
            )
            return backup_path

        lines = ["model_list:"]
        for item in active_routes:
            lines.extend([
                f"  - model_name: {yaml_quote(item.model_alias)}",
                "    litellm_params:",
                f"      model: {yaml_quote(item.litellm_model)}",
                f"      api_key: {yaml_quote('os.environ/' + item.env_name)}",
            ])
            if item.api_base:
                lines.append(f"      api_base: {yaml_quote(item.api_base)}")

        lines.extend([
            "",
            "router_settings:",
            f"  routing_strategy: {yaml_quote(settings.routing_strategy)}",
            f"  num_retries: {settings.num_retries}",
            "",
            "general_settings:",
            '  master_key: "os.environ/LITELLM_MASTER_KEY"',
            "",
        ])

        atomic_write_text(self.config_file, "\n".join(lines))
        return backup_path

    def list_backups(self) -> list[Path]:
        if not self.backups_dir.exists():
            return []
        return sorted(self.backups_dir.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True)

    def _backup_file(self, path: Path) -> Path | None:
        if not path.exists() or path.stat().st_size == 0:
            return None
        self.backups_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        backup = self.backups_dir / f"{path.name}.backup-{stamp}"
        shutil.copy2(path, backup)
        self._prune_backups(path.name, keep=25)
        return backup

    def _prune_backups(self, prefix_name: str, keep: int = 25) -> None:
        if not self.backups_dir.exists():
            return
        matching = sorted(
            [p for p in self.backups_dir.iterdir() if p.name.startswith(f"{prefix_name}.backup-")],
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        for old in matching[keep:]:
            try:
                old.unlink()
            except OSError:
                pass
