from __future__ import annotations

from pathlib import Path

from app.core.models import PROVIDERS, RouteItem, RouterSettings
from app.core.secrets import SecretStore, SecretStoreError
from app.core.server import RouterServer
from app.core.storage import CompatibilityError, RouterStorage


class RouterController:
    """Слой бизнес-логики без Qt — используется и GUI, и тестами."""

    def __init__(self, root_dir: Path, log_callback=None) -> None:
        self.root = Path(root_dir).resolve()
        self.storage = RouterStorage(self.root)
        self.secrets = SecretStore()
        self.server = RouterServer(self.root, self.storage, self.secrets, log_callback)
        from app.core.bus import NullBus

        self.bus = NullBus()

    # ---------- провайдеры ----------
    @staticmethod
    def provider_choices() -> dict[str, tuple[str, str]]:
        return PROVIDERS

    @staticmethod
    def build_litellm_model(provider_key: str, model_id: str) -> str:
        provider_key = provider_key.strip().lower()
        model_id = model_id.strip()
        if provider_key not in PROVIDERS:
            raise ValueError(f"Неизвестный провайдер: {provider_key}")
        prefix = PROVIDERS[provider_key][1]
        if not model_id:
            raise ValueError("ID модели не может быть пустым.")
        if model_id.startswith(prefix + "/"):
            return model_id
        return f"{prefix}/{model_id}"

    def list_routes(self) -> list[RouteItem]:
        return self.storage.load_routes()

    def add_route(
        self,
        provider_key: str,
        model_id: str,
        api_key: str,
        api_base: str = "",
        model_alias: str = "unified",
    ) -> RouteItem:
        provider_name = PROVIDERS[provider_key][0]
        litellm_model = self.build_litellm_model(provider_key, model_id)
        if provider_key == "custom" and not api_base.strip():
            raise ValueError("Для OpenAI-compatible провайдера нужен Base URL.")
        if not api_key.strip():
            raise ValueError("Пустой ключ — отмена.")

        routes = self.storage.load_routes()
        self.storage.validate_group_compatibility(routes, model_alias, litellm_model)

        env_name = self.storage.next_env_name(routes)

        item = RouteItem(
            provider=provider_name,
            litellm_model=litellm_model,
            env_name=env_name,
            api_base=api_base.strip(),
            model_alias=model_alias.strip() or "unified",
        )
        routes.append(item)
        self.storage.save_routes(routes)
        try:
            self.storage.write_config(routes, self.storage.load_settings())
        except Exception:
            self._rollback_routes(routes[:-1])
            raise
        try:
            self.secrets.set_api_key(env_name, api_key)
            self.secrets.ensure_master_key()
            self.server.invalidate_secret_cache()
        except Exception:
            self._rollback_routes(routes[:-1])
            try:
                self.secrets.delete_api_key(env_name)
            except Exception:
                pass
            raise
        return item

    def update_route(
        self,
        env_name: str,
        provider_key: str,
        model_id: str,
        api_key: str | None,
        api_base: str = "",
        model_alias: str = "unified",
    ) -> RouteItem:
        routes = self.storage.load_routes()
        index = next((i for i, r in enumerate(routes) if r.env_name == env_name), -1)
        if index < 0:
            raise ValueError("Подключение не найдено.")

        provider_name = PROVIDERS[provider_key][0]
        litellm_model = self.build_litellm_model(provider_key, model_id)
        if provider_key == "custom" and not api_base.strip():
            raise ValueError("Для OpenAI-compatible провайдера нужен Base URL.")

        self.storage.validate_group_compatibility(
            routes, model_alias, litellm_model, ignore_env_name=env_name
        )

        item = RouteItem(
            provider=provider_name,
            litellm_model=litellm_model,
            env_name=env_name,
            api_base=api_base.strip(),
            model_alias=model_alias.strip() or "unified",
            enabled=routes[index].enabled,
        )
        previous = routes[index]
        routes[index] = item
        self.storage.save_routes(routes)
        try:
            self.storage.write_config(routes, self.storage.load_settings())
        except Exception:
            routes[index] = previous
            self._rollback_routes(routes)
            raise
        if api_key is not None and api_key.strip():
            try:
                self.secrets.set_api_key(env_name, api_key)
                self.server.invalidate_secret_cache()
            except Exception:
                routes[index] = previous
                self._rollback_routes(routes)
                raise
        return item

    def remove_route(self, env_name: str) -> RouteItem:
        routes = self.storage.load_routes()
        item = next((r for r in routes if r.env_name == env_name), None)
        if item is None:
            raise ValueError("Подключение не найдено.")
        remaining = [r for r in routes if r.env_name != env_name]
        settings = self.storage.load_settings()
        if settings.manual_route_env == env_name:
            settings.manual_route_env = ""
            self.storage.save_settings(settings)
        self.storage.save_routes(remaining)
        try:
            self.storage.write_config(remaining, settings)
        except Exception:
            self._rollback_routes(routes)
            raise
        self.secrets.delete_api_key(env_name)
        self.server.invalidate_secret_cache()
        return item

    def set_route_enabled(self, env_name: str, enabled: bool) -> None:
        routes = self.storage.load_routes()
        settings = self.storage.load_settings()
        for item in routes:
            if item.env_name == env_name:
                item.enabled = enabled
                if not enabled and settings.manual_route_env == env_name:
                    settings.manual_route_env = ""
                    self.storage.save_settings(settings)
                break
        else:
            raise ValueError("Подключение не найдено.")
        self.storage.save_routes(routes)
        self.storage.write_config(routes, settings)

    def has_secret(self, env_name: str) -> bool:
        return bool(self.secrets.get_api_key(env_name))

    def _rollback_routes(self, routes: list[RouteItem]) -> None:
        """Возвращает routes.json/config.yaml при ошибке записи секрета."""
        try:
            self.storage.save_routes(routes)
            self.storage.write_config(routes, self.storage.load_settings())
        except Exception:
            pass

    # ---------- настройки ----------
    def load_settings(self) -> RouterSettings:
        return self.storage.load_settings()

    def save_settings(self, settings: RouterSettings) -> None:
        previous = self.load_settings()
        self.storage.save_settings(settings)
        try:
            self.storage.write_config(self.list_routes(), settings)
        except Exception:
            self.storage.save_settings(previous)
            raise

    def rebuild_config(self) -> None:
        self.storage.write_config(self.storage.load_routes(), self.storage.load_settings())

    # ---------- сервер ----------
    def start_server(self) -> None:
        self.server.start(self.storage.load_routes(), self.storage.load_settings())

    def stop_server(self) -> None:
        self.server.stop()

    def restart_server(self) -> None:
        self.server.restart(self.storage.load_routes(), self.storage.load_settings())

    def master_key(self) -> str:
        value = self.secrets.ensure_master_key()
        self.server.invalidate_secret_cache()
        return value

    def regenerate_master_key(self) -> str:
        value = self.secrets.regenerate_master_key()
        self.server.invalidate_secret_cache()
        return value

    def shutdown(self) -> None:
        self.server.shutdown()


__all__ = [
    "RouterController",
    "CompatibilityError",
    "SecretStoreError",
]
