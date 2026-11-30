"""Единственная, строго ограниченная точка доступа HTML к Python backend."""

from __future__ import annotations

from datetime import datetime
import json
import os
import threading
import time
import mimetypes
import urllib.parse
import uuid
from dataclasses import asdict
from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import QObject, QTimer, Qt, Signal, Slot
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QInputDialog, QLineEdit, QDialog, QDialogButtonBox,
    QLabel, QPlainTextEdit, QVBoxLayout,
)

from app.core.models import RouterSettings
from app.core.secrets import redact_secrets
from app.ui.window_chrome import begin_window_move
from app.ui.workers import TaskRunner


class WebBridge(QObject):
    response = Signal(str, str)
    changed = Signal(str)
    notice = Signal(str, str)
    secret_prompt = Signal(dict, dict, object)
    window_action_requested = Signal(str)
    clipboard_requested = Signal(str)
    save_logs_prompt = Signal(object, object)
    image_prompt = Signal(object, object)
    agent_input_prompt = Signal(object, object)

    def __init__(self, controller, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.controller = controller
        self.runner = TaskRunner(self)
        from app.core.agent.local_admin import LocalRouterAssistant
        self.assistant = LocalRouterAssistant(controller)
        self._assistant_prepare_cancel = threading.Event()
        self._agent_cancel = threading.Event()
        self._agent_images: dict[str, tuple[str, bytes, str]] = {}
        self._agent_images_lock = threading.RLock()
        self._mutation_lock = threading.RLock()
        self._actions: dict[str, Callable[[dict[str, Any]], Any]] = {
            "snapshot": lambda _p: self.snapshot(),
            "server_start": lambda _p: self._server(self.controller.start_server),
            "server_stop": lambda _p: self._server(self.controller.stop_server),
            "server_restart": lambda _p: self._server(self.controller.restart_server),
            "copy_api_address": lambda _p: self._copy("api_address"),
            "copy_master_key": lambda _p: self._copy("master_key"),
            "regenerate_master_key": lambda _p: self._regenerate(),
            "save_settings": self._save_settings,
            "clear_logs": lambda _p: self.controller.server.clear_logs(),
            "save_logs": lambda _p: self._save_logs(),
            "list_backups": lambda _p: [p.name for p in self.controller.storage.list_backups()],
            "window_action": self._window_action,
            "agent_run": self._agent_run,
            "agent_cancel": self._agent_cancel_request,
            "local_agent_run": self._local_agent_run,
            "local_agent_cancel": self._agent_cancel_request,
            "local_model_prepare": self._assistant_prepare,
            "agent_select_images": self._agent_select_images,
            "agent_clear_image": self._agent_clear_image,
            "refresh_ratings": self._refresh_ratings,
            "rate_request": self._rate_request,
            "save_local_rating": self._save_local_rating,
            "set_model_tool_support": self._set_model_tool_support,
            "set_model_predecessor": self._set_model_predecessor,
            "confirm_benchmark_mapping": self._confirm_benchmark_mapping,
            "reject_benchmark_mapping": lambda p: self.controller.get_registry().set_benchmark_model_mapping_status(
                str(p.get("id", "")), "rejected"),
            "create_provider": self._create_provider,
            "update_provider": lambda p: self.controller.update_provider(str(p.get("id", "")), p),
            "delete_provider": lambda p: self.controller.delete_provider(str(p.get("id", ""))),
            "create_credential": self._prompt_credential,
            "create_azure_credential": self._prompt_credential,
            "replace_key": lambda p: self._prompt_credential({**p, "replace": True}),
            "update_credential": self._update_credential,
            "delete_credential": self._delete_credential,
            "check_credential": self._check_credential,
            "discover": self._discover,
            "rename_model": self._rename_model,
            "add_alias": lambda p: self.controller.get_registry().add_alias(str(p.get("id", "")), str(p.get("alias", ""))),
            "update_model": lambda p: self.controller.update_model(str(p.get("id", "")), p),
            "update_source": lambda p: self.controller.update_source(str(p.get("id", "")), p),
            "merge_models": lambda p: self.controller.get_registry().merge_models(str(p.get("target_id", "")), str(p.get("source_id", ""))),
            "split_source": lambda p: self.controller.get_registry().split_source(str(p.get("id", ""))),
            "resolve_match": lambda p: self.controller.get_registry().resolve_match_suggestion(str(p.get("id", "")), str(p.get("decision", ""))),
            "create_category": lambda p: self.controller.create_category(p),
            "rename_category": lambda p: self.controller.get_registry().rename_category(str(p.get("id", "")), str(p.get("name", ""))),
            "delete_category": lambda p: self.controller.get_registry().delete_category(str(p.get("id", ""))),
            "restore_source": lambda p: self.controller.restore_source(str(p.get("id", ""))),
            "add_manual_model": self._manual_model,
        }
        self._timer = QTimer(self)
        self._timer.setInterval(1500)
        self._timer.timeout.connect(self.refresh)
        self.window = None
        self.secret_prompt.connect(self._show_secret_prompt, Qt.ConnectionType.QueuedConnection)
        self.window_action_requested.connect(self._apply_window_action, Qt.ConnectionType.QueuedConnection)
        self.clipboard_requested.connect(self._set_clipboard, Qt.ConnectionType.QueuedConnection)
        self.save_logs_prompt.connect(self._show_save_logs, Qt.ConnectionType.QueuedConnection)
        self.image_prompt.connect(self._show_image_prompt, Qt.ConnectionType.QueuedConnection)
        self.agent_input_prompt.connect(self._show_agent_input_prompt, Qt.ConnectionType.QueuedConnection)
        self._discovery_file = Path(self.controller.root) / "settings" / "discovery.json"
        self._discovery_timer = QTimer(self)
        self._discovery_timer.setInterval(60 * 60 * 1000)
        self._discovery_timer.timeout.connect(self._scheduled_discovery)
        self._rating_timer = QTimer(self)
        self._rating_timer.setInterval(24 * 60 * 60 * 1000)
        self._rating_timer.timeout.connect(self._scheduled_rating_refresh)
        from app.ui.rating_progress import RatingProgressGate
        self._rating_progress_gate = RatingProgressGate()

    def start_background_tasks(self) -> None:
        """Start application-only timers after the real main window is ready."""
        if not self._timer.isActive():
            self._timer.start()
        if not self._discovery_timer.isActive():
            self._discovery_timer.start()
            QTimer.singleShot(900, self._scheduled_discovery)
        if not self._rating_timer.isActive():
            self._rating_timer.start()
            QTimer.singleShot(1800, self._scheduled_rating_refresh)

    def _prepare_local_assistant_background(self) -> None:
        """Download once when absent and warm the private local model off the GUI thread."""
        self.runner.submit(
            lambda progress: self.assistant.prepare(
                progress=progress, cancel_event=self._assistant_prepare_cancel,
            ),
            on_success=lambda _result: self.notice.emit("INFO", "Локальный ИИ загружен в память и готов."),
            on_progress=lambda message: self.notice.emit("INFO", message),
            on_error=lambda _message: self.notice.emit("WARN", "Не удалось подготовить локальную модель; повторите в разделе Ассистент."),
        )

    def _safe_error(self, exc: Exception) -> str:
        try:
            env_names = [r.env_name for r in self.controller.list_routes()]
            if self.controller.registry is not None:
                env_names += [c["keyring_ref"] for c in self.controller.registry.list_credentials()]
            secrets = self.controller.secrets.collect_all_secrets(env_names)
        except Exception:
            secrets = []
        return redact_secrets(str(exc) or exc.__class__.__name__, secrets)

    @Slot(result=bool)
    def beginWindowMove(self) -> bool:
        """Start native window movement from an explicit title-bar drag."""
        return bool(self.window is not None and begin_window_move(self.window))

    @Slot(str, str, str)
    def request(self, request_id: str, action: str, payload_json: str) -> None:
        handler = self._actions.get(action)
        if handler is None:
            self.response.emit(request_id, json.dumps({"ok": False, "error": "Действие не поддерживается."}))
            return
        try:
            payload = json.loads(payload_json or "{}")
        except (ValueError, TypeError):
            self.response.emit(request_id, json.dumps({"ok": False, "error": "Некорректные параметры действия."}))
            return
        values = payload if isinstance(payload, dict) else {}
        if action in {"agent_run", "local_agent_run"}:
            self._agent_cancel.clear()
        if action == "local_model_prepare":
            self._assistant_prepare_cancel.clear()
        if action == "refresh_ratings":
            self._rating_progress_gate.reset()

        def work(progress=None):
            if action in {"agent_run", "local_agent_run", "refresh_ratings"}:
                before = self._route_fingerprint() if action in {"agent_run", "local_agent_run"} else None
                before_models = ({item["id"] for item in self.controller.get_registry().list_models(include_inactive=True)}
                                 if action in {"agent_run", "local_agent_run"} else set())
                result = handler(values, progress=progress)
                if action in {"agent_run", "local_agent_run"}:
                    after_models = {item["id"] for item in self.controller.get_registry().list_models(include_inactive=True)}
                    if after_models - before_models:
                        self._recompute_rating_catalog()
                if action in {"agent_run", "local_agent_run"} and before != self._route_fingerprint() and self.controller.server.is_running:
                    self.controller.restart_server()
                return result

            with self._mutation_lock:
                before_models = ({item["id"] for item in self.controller.get_registry().list_models(include_inactive=True)}
                                 if action in {"create_credential", "discover", "add_manual_model"} else set())
                result = handler(values, progress=progress) if action in {
                    "local_model_prepare",
                } else handler(values)
                after_models = ({item["id"] for item in self.controller.get_registry().list_models(include_inactive=True)}
                                if action in {"create_credential", "discover", "add_manual_model"} else before_models)
                if after_models - before_models:
                    self._recompute_rating_catalog()
                needs_restart = action in {
                    "create_credential", "create_azure_credential", "replace_key", "delete_credential", "discover", "check_credential",
                    "add_manual_model", "merge_models", "split_source", "add_alias",
                    "update_source", "save_settings", "update_provider",
                }
                if action == "update_credential":
                    needs_restart = any(k in values for k in ("priority", "status", "api_key"))
                if action == "update_model":
                    needs_restart = "name" in values or "categories" in values
                if needs_restart and self.controller.server.is_running:
                    active = [s for s in self.controller.smart_sources()
                              if s.get("enabled") and s.get("status") == "active"]
                    if active:
                        self.controller.restart_server()
                    else:
                        self.controller.stop_server()
                return result

    def _route_fingerprint(self):
        try:
            return tuple(sorted((str(item.get("logical_model_id", "")), str(item.get("model", "")),
                                 str(item.get("litellm_model", "")), bool(item.get("enabled")),
                                 str(item.get("credential", "")), int(item.get("priority", 0)))
                                for item in self.controller.smart_sources()))
        except Exception:
            return None

        self.runner.submit(
            work,
            on_success=lambda data: self.response.emit(
                request_id, json.dumps({"ok": True, "data": data}, ensure_ascii=False, default=str)
            ),
            on_error=lambda error: self._rating_refresh_failed(request_id, action, error),
            on_progress=(
                (lambda message: self._emit_agent_progress(message))
                if action in {"agent_run", "local_model_prepare"} else
                (lambda message: self._emit_rating_progress(message))
                if action == "refresh_ratings" else
                (lambda message: self.notice.emit("INFO", self._safe_error(RuntimeError(message))))
            ),
        )

    def _emit_agent_progress(self, message: str) -> None:
        try:
            event = json.loads(message)
        except (ValueError, TypeError):
            event = {"state": "progress", "message": str(message)[:240]}
        if isinstance(event, dict) and event.get("phase") in {"download", "extract"}:
            event["state"] = "downloading"
            progress = {key: event[key] for key in ("phase", "filename", "received", "total") if key in event}
            self.changed.emit(json.dumps({"agent_progress": event, "local_model": {"progress": progress}},
                                         ensure_ascii=False, default=str))
            return
        self.changed.emit(json.dumps({"agent_progress": event}, ensure_ascii=False, default=str))

    def _emit_rating_progress(self, message: str) -> None:
        from app.ui.rating_progress import format_rating_progress
        try:
            payload = json.loads(str(message))
        except (ValueError, TypeError):
            payload = {}
        if not isinstance(payload, dict) or not self._rating_progress_gate.should_emit(payload):
            return
        self.changed.emit(json.dumps(
            {"benchmark_progress": {"text": format_rating_progress(payload)}},
            ensure_ascii=False,
        ))

    def _rating_refresh_failed(self, request_id: str, action: str, error: str) -> None:
        if action == "refresh_ratings":
            self._emit_rating_progress(json.dumps({"status": "error"}))
        self.response.emit(
            request_id,
            json.dumps({"ok": False, "error": self._safe_error(RuntimeError(error))}, ensure_ascii=False),
        )

    def execute(self, action: str, payload: dict[str, Any] | None = None) -> Any:
        """Синхронный вызов для автотестов; GUI использует request()."""
        handler = self._actions.get(action)
        if handler is None:
            raise ValueError("Действие не поддерживается.")
        return handler(payload or {})

    def snapshot(self) -> dict[str, Any]:
        registry = self.controller.get_registry()
        monitor = getattr(self.controller, "event_monitor", None)
        if monitor is not None:
            monitor.process()
        settings = self.controller.load_settings()
        routes = self.controller.list_routes()
        started = self.controller.server.started_at
        uptime = int((datetime.now() - started).total_seconds()) if started and self.controller.server.is_running else 0
        data = {
            "server": {
                "state": self.controller.server.state,
                "pid": self.controller.server.pid,
                "uptime": uptime,
                "address": self.controller.server.api_address(settings),
                "log_version": self.controller.server.log_version,
            },
            "settings": settings.to_dict(),
            "routes": [
                {**r.to_dict(), "has_key": self.controller.has_secret(r.env_name)} for r in routes
            ],
            "logs": self.controller.server.log_lines(),
            "errors": self.controller.server.error_lines(),
            "providers": [], "credentials": [], "models": [], "categories": [],
            "excluded": [], "suggestions": [], "history": [],
            "assistant_links": [],
            "local_model": self.assistant.status(),
        }
        if registry is not None:
            extra = registry.snapshot()
            if isinstance(extra, dict):
                data.update(extra)
            from app.ui.model_order import sort_catalog_models
            data["models"] = sort_catalog_models(data.get("models", []))
            data["assistant_links"] = registry.list_assistant_links()
            from app.core.agent import RouterAgent
            data["agent_models"] = RouterAgent(self.controller).list_tool_capable_models()
            from app.core.ratings.sources import get_source_catalog
            saved_sources = {item["source_id"]: item for item in registry.list_benchmark_fetch_states()}
            data["benchmark_status"] = [
                {"source_id": item.source_id, "name": item.name,
                 "status": saved_sources.get(item.source_id, {}).get("status", item.state),
                 "reason": item.reason,
                 "last_success_at": saved_sources.get(item.source_id, {}).get("last_success_at"),
                 "next_refresh_at": saved_sources.get(item.source_id, {}).get("next_refresh_at"),
                 "error_text": saved_sources.get(item.source_id, {}).get("error_text", "")}
                for item in get_source_catalog()
            ]
        if monitor is not None:
            data["history"] = registry.list_proxy_events(200)
        return data

    def refresh(self) -> None:
        try:
            self.changed.emit(json.dumps(self.snapshot(), ensure_ascii=False, default=str))
        except Exception as exc:
            self.notice.emit("ERROR", self._safe_error(exc))

    def _server(self, operation) -> dict[str, Any]:
        operation()
        self.refresh()
        return self.snapshot()["server"]

    def _copy(self, target: str) -> str:
        if target not in {"api_address", "master_key"}:
            raise ValueError("Недопустимый тип данных для буфера обмена.")
        # Не передаём скопированный текст сигналом: QWebChannel сериализует
        # Qt-сигналы в JavaScript, поэтому master key нельзя класть в payload.
        self.clipboard_requested.emit(target)
        return "Скопировано в буфер обмена."

    def _set_clipboard(self, target: str) -> None:
        if target == "master_key":
            value = self.controller.master_key()
        elif target == "api_address":
            value = self.controller.server.api_address(self.controller.load_settings())
        else:
            return
        QApplication.clipboard().setText(value)

    def _regenerate(self) -> str:
        self.controller.regenerate_master_key()
        return "Новый master key сохранён в Windows Credential Manager."

    def _save_settings(self, payload: dict[str, Any]) -> None:
        settings = RouterSettings.from_dict({**self.controller.load_settings().to_dict(), **payload})
        self.controller.save_settings(settings)
        self.refresh()

    def _save_logs(self) -> str:
        result: list[str] = []
        error: list[Exception] = []
        done = threading.Event()
        self.save_logs_prompt.emit(self.controller.server.log_lines(), (result, error, done))
        if not done.wait(300):
            raise RuntimeError("Диалог сохранения журнала превысил время ожидания.")
        if error:
            raise error[0]
        return result[0] if result else "Сохранение отменено."

    def _show_save_logs(self, lines, context) -> None:
        result, error, done = context
        try:
            path, _ = QFileDialog.getSaveFileName(
                self.window, "Сохранить журнал", "router-logs.txt", "Текстовые файлы (*.txt)"
            )
            if path:
                Path(path).write_text("\n".join(lines), encoding="utf-8")
                result.append("Журнал сохранён без API-ключей.")
            else:
                result.append("Сохранение отменено.")
        except Exception as exc:
            error.append(exc)
        finally:
            done.set()

    def _create_provider(self, payload: dict[str, Any]) -> Any:
        return self.controller.create_provider(payload)

    def _assistant_prepare(self, _payload: dict[str, Any], *, progress=None) -> dict:
        if self._assistant_prepare_cancel.is_set():
            raise RuntimeError("Подготовка локальной модели отменена при закрытии приложения.")
        return self.assistant.prepare(
            progress=progress, cancel_event=self._assistant_prepare_cancel,
        )

    def shutdown_background(self) -> None:
        self._assistant_prepare_cancel.set()
        self._agent_cancel.set()
        with self._agent_images_lock:
            self._agent_images.clear()

    def shutdown_local_assistant(self) -> None:
        """Terminate the private local inference child before the GUI exits."""
        self._assistant_prepare_cancel.set()
        self._agent_cancel.set()
        self.assistant.stop()

    def _window_action(self, payload: dict[str, Any]) -> bool:
        action = str(payload.get("action", ""))
        if action not in {"minimize", "maximize", "close"}:
            raise ValueError("Неизвестное действие окна.")
        self.window_action_requested.emit(action)
        return True

    def _apply_window_action(self, name: str) -> None:
        if self.window is None:
            return
        action = {"minimize": self.window.showMinimized,
                  "maximize": self.window.toggle_maximized,
                  "close": self.window.close}.get(name)
        if action:
            action()

    def _agent_run(self, payload: dict[str, Any], *, progress=None) -> dict:
        from app.core.agent import RouterAgent

        model = str(payload.get("model", "")).strip()
        prompt = str(payload.get("text", ""))
        if not prompt.strip() or len(prompt) > 32000:
            raise ValueError("Введите запрос длиной от 1 до 32 000 символов.")
        image_ids = payload.get("image_ids", [])
        if not isinstance(image_ids, list) or len(image_ids) > 5:
            raise ValueError("Можно прикрепить не более 5 изображений.")
        with self._agent_images_lock:
            try:
                images = [self._agent_images[str(image_id)][1:] for image_id in image_ids]
            except KeyError:
                raise ValueError("Одно из прикреплённых изображений устарело; прикрепите его повторно.") from None

        def secure_prompt(provider_id: str, name: str) -> str:
            result = self._prompt_credential({"provider_id": provider_id, "name": name})
            if not isinstance(result, dict) or not result.get("id"):
                return ""
            return str(result["id"])

        def report(event: dict) -> None:
            if progress:
                progress(json.dumps(event, ensure_ascii=False, default=str))

        agent = RouterAgent(self.controller, secure_prompt=secure_prompt,
                            progress_callback=report)
        try:
            response = agent.run(prompt, model=model,
                                 reasoning_effort=str(payload["reasoning_effort"])
                                 if payload.get("reasoning_effort") else None,
                                 images=images, cancel_event=self._agent_cancel)
            return {"text": response.text, "model": response.model,
                    "tool_calls": response.tool_calls}
        finally:
            with self._agent_images_lock:
                for image_id in image_ids:
                    self._agent_images.pop(str(image_id), None)

    def _agent_cancel_request(self, _payload: dict[str, Any]) -> str:
        self._agent_cancel.set()
        self.assistant.cancel()
        return "Отмена запрошена."

    def _request_agent_input(self) -> str:
        result: dict[str, str] = {}
        errors: list[Exception] = []
        done = threading.Event()
        self.agent_input_prompt.emit(result, (errors, done))
        if not done.wait(1800):
            raise RuntimeError("Окно ввода задачи закрыто по таймауту.")
        if errors:
            raise errors[0]
        text = result.get("text", "")
        if not text.strip():
            raise ValueError("Задача отменена или текст не введён.")
        if len(text) > 32_000:
            raise ValueError("Запрос не должен превышать 32 000 символов.")
        return text

    def _show_agent_input_prompt(self, result: dict, context: object) -> None:
        errors, done = context
        try:
            dialog = QDialog(self.window)
            dialog.setWindowTitle("Задача для локального помощника")
            dialog.setMinimumSize(680, 430)
            layout = QVBoxLayout(dialog)
            layout.addWidget(QLabel("Введите задачу. Текст останется в Python-процессе и не передаётся JavaScript/WebEngine."))
            editor = QPlainTextEdit(dialog)
            editor.setPlaceholderText("Например: добавь провайдера из этих данных и обнаружь его модели…")
            editor.setMaximumBlockCount(12000)
            layout.addWidget(editor, 1)
            counter = QLabel("0 / 32 000")
            layout.addWidget(counter)
            buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel | QDialogButtonBox.StandardButton.Ok)
            buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Отправить локальной модели")
            buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Отмена")
            layout.addWidget(buttons)
            editor.textChanged.connect(lambda: counter.setText(f"{len(editor.toPlainText()):,} / 32 000".replace(",", " ")))
            editor.textChanged.connect(lambda: buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(
                bool(editor.toPlainText().strip()) and len(editor.toPlainText()) <= 32_000))
            buttons.accepted.connect(dialog.accept)
            buttons.rejected.connect(dialog.reject)
            if dialog.exec() == QDialog.DialogCode.Accepted:
                result["text"] = editor.toPlainText()
        except Exception as exc:
            errors.append(exc)
        finally:
            done.set()

    def _local_agent_run(self, payload: dict[str, Any], *, progress=None) -> dict:
        if "text" in payload or "prompt" in payload:
            raise ValueError("Текст задачи принимается только в нативном окне, не через WebEngine/QWebChannel.")
        if payload:
            raise ValueError("Для локальной задачи не разрешены параметры из WebEngine.")
        prompt = self._request_agent_input()
        return self.assistant.run_task(prompt, cancel_event=self._agent_cancel, progress=progress)

    def _agent_select_images(self, _payload: dict[str, Any], *, progress=None) -> dict:
        del progress
        result: dict[str, Any] = {}
        error: list[Exception] = []
        done = threading.Event()
        self.image_prompt.emit(result, (error, done))
        if not done.wait(300):
            raise RuntimeError("Выбор изображений закрыт по таймауту.")
        if error:
            raise error[0]
        return result

    def _show_image_prompt(self, result: dict, context: object) -> None:
        error, done = context
        try:
            paths, _ = QFileDialog.getOpenFileNames(
                self.window, "Выбрать изображения для модели", "",
                "Изображения (*.png *.jpg *.jpeg *.webp *.gif)",
            )
            if not paths:
                return
            if len(paths) > 5:
                raise ValueError("Выберите не более 5 изображений.")
            with self._agent_images_lock:
                if len(self._agent_images) + len(paths) > 5:
                    raise ValueError("В одном запросе можно прикрепить не более 5 изображений.")
            from PySide6.QtGui import QImageReader
            attachments = []
            new_items = {}
            total_bytes = 0
            for value in paths:
                path = Path(value).resolve()
                if not path.is_file() or path.stat().st_size > 20 * 1024 * 1024:
                    raise ValueError("Каждое изображение должно занимать не более 20 МБ.")
                reader = QImageReader(str(path))
                if not reader.canRead():
                    raise ValueError(f"Не удалось прочитать изображение: {path.name}")
                mime = mimetypes.guess_type(path.name)[0] or ""
                if mime not in {"image/png", "image/jpeg", "image/webp", "image/gif"}:
                    raise ValueError(f"Неподдерживаемый формат: {path.name}")
                data = path.read_bytes()
                total_bytes += len(data)
                attachment_id = uuid.uuid4().hex
                new_items[attachment_id] = (path.name, mime, data)
                attachments.append({"id": attachment_id, "name": path.name, "size": len(data)})
            if total_bytes > 40 * 1024 * 1024:
                raise ValueError("Общий размер изображений превышает 40 МБ.")
            with self._agent_images_lock:
                self._agent_images.update(new_items)
            result["attachments"] = attachments
        except Exception as exc:
            error.append(exc)
        finally:
            done.set()

    def _agent_clear_image(self, payload: dict[str, Any]) -> bool:
        image_id = str(payload.get("id", ""))
        with self._agent_images_lock:
            return self._agent_images.pop(image_id, None) is not None

    def _refresh_ratings(self, _payload: dict[str, Any], *, progress=None) -> dict:
        import httpx
        from app.core.ratings.catalog import RatingCatalogService
        from app.core.ratings.service import BenchmarkRefreshService

        registry = self.controller.get_registry()
        before = {item["source_id"]: item.get("content_hash", "")
                  for item in registry.list_benchmark_fetch_states()}
        with httpx.Client(follow_redirects=False) as client:
            service = BenchmarkRefreshService(registry, client)
            report = service.refresh_all(force=bool(_payload.get("force", True)), progress=(
                (lambda item: progress(json.dumps(asdict(item), ensure_ascii=False))) if progress else None
            ))
        after = {item["source_id"]: item.get("content_hash", "")
                 for item in registry.list_benchmark_fetch_states()}
        changed_sources = {key for key, value in after.items() if value and before.get(key) != value}
        mappings = []
        recalculated = []
        if changed_sources:
            catalog = RatingCatalogService(registry)
            mappings = catalog.suggest_model_mappings()
            parents = {key.split(":", 1)[0] for key in changed_sources}
            confirmed = [m for m in registry.list_benchmark_model_mappings(status="confirmed")
                         if m["source_id"] in parents]
            affected = {m["logical_model_id"] for m in confirmed if m.get("logical_model_id")}
            if affected:
                recalculated = catalog.recompute_catalog(affected)
        if progress:
            progress(json.dumps({"status": "completed"}, ensure_ascii=False))
        return {"sources": [item.__dict__ for item in report],
                "changed_sources": sorted(changed_sources), "mappings_updated": len(mappings),
                "models_recalculated": len(recalculated)}

    def _recompute_rating_catalog(self, *, model_ids=None) -> list[dict]:
        from app.core.ratings.catalog import RatingCatalogService
        registry = self.controller.get_registry()
        service = RatingCatalogService(registry)
        service.suggest_model_mappings()
        return service.recompute_catalog(model_ids)

    def _scheduled_rating_refresh(self) -> None:
        # The service owns its own per-source due check; launching this harmless
        # worker at start lets it refresh only missing/expired sources.
        if not self.controller.get_registry().list_models(include_inactive=True):
            return
        self._rating_progress_gate.reset()

        def completed(_result) -> None:
            self.refresh()

        self.runner.submit(
            lambda progress: self._refresh_ratings({"force": False}, progress=progress),
            on_success=completed,
            on_progress=self._emit_rating_progress,
            on_error=lambda message: self.notice.emit("WARN", self._safe_error(RuntimeError(message))),
        )

    def _rate_request(self, payload: dict[str, Any]) -> int:
        request_id = str(payload.get("request_id", "")).strip()
        source_id = str(payload.get("source_id", "")).strip()
        vote = str(payload.get("vote", ""))
        if vote not in {"positive", "negative", ""}:
            raise ValueError("Оценка должна быть positive или negative.")
        return self.controller.get_registry().set_rating_telemetry_vote(
            request_id, vote, source_id=source_id or None,
        )

    def _save_local_rating(self, payload: dict[str, Any]) -> dict:
        model_id = str(payload.get("id", "")).strip()
        rating = payload.get("rating")
        if not model_id or not isinstance(rating, dict):
            raise ValueError("Не указана модель или оценка.")
        allowed = {"coding", "reasoning", "complex_tasks", "stability", "speed"}
        values = {key: value for key, value in rating.items() if key in allowed and value is not None}
        if not values:
            raise ValueError("Введите хотя бы одну оценку 0–100.")
        text = str(payload.get("note", "")).strip()
        sources = payload.get("sources", [])
        if not isinstance(sources, list):
            sources = []
        evidence = {"sources": [str(item)[:240] for item in sources],
                    "date": str(payload.get("date", ""))[:32], "confidence": str(payload.get("confidence", ""))[:240]}
        registry = self.controller.get_registry()
        note = registry.add_model_rating_note(model_id, text=text, ratings=values,
                                              evidence=evidence, accepted=True, author="user")
        from app.core.ratings.catalog import RatingCatalogService
        RatingCatalogService(registry).recompute_catalog([model_id])
        return {"note_id": note["id"], "model_id": model_id, "saved": True}

    def _set_model_tool_support(self, payload: dict[str, Any]) -> dict:
        model_id = str(payload.get("model_id", "")).strip()
        enabled = payload.get("enabled")
        if type(enabled) is not bool:
            raise ValueError("Флаг поддержки инструментов должен быть логическим.")
        registry = self.controller.get_registry()
        model = registry.get_model(model_id)
        metadata = dict(model.get("metadata") or {})
        current = metadata.get("capabilities", [])
        capabilities = dict(current) if isinstance(current, dict) else {
            str(item): True for item in current
        }
        if enabled:
            capabilities["tools"] = True
        else:
            capabilities.pop("tools", None)
            capabilities.pop("tool_calling", None)
        metadata["capabilities"] = capabilities
        metadata["supports_tools"] = enabled
        registry.set_model_metadata(model_id, metadata)
        return {"model_id": model_id, "supports_tools": enabled}

    def _set_model_predecessor(self, payload: dict[str, Any]) -> dict:
        model_id = str(payload.get("model_id", "")).strip()
        predecessor_id = str(payload.get("predecessor_model_id", "")).strip()
        if payload.get("same_class_confirmed") is not True:
            raise ValueError("Подтвердите, что это прямой предшественник того же класса.")
        registry = self.controller.get_registry()
        relation = registry.set_model_predecessor(model_id, predecessor_id, same_class_confirmed=True)
        from app.core.ratings.catalog import RatingCatalogService
        RatingCatalogService(registry).recompute_catalog([model_id])
        return relation

    def _confirm_benchmark_mapping(self, payload: dict[str, Any]) -> dict:
        mapping_id = str(payload.get("id", "")).strip()
        model_id = str(payload.get("model_id", "")).strip()
        if not model_id:
            raise ValueError("Выберите логическую модель для подтверждения сопоставления.")
        registry = self.controller.get_registry()
        mapped = registry.confirm_benchmark_model_mapping(mapping_id, model_id)
        from app.core.ratings.catalog import RatingCatalogService
        RatingCatalogService(registry).recompute_catalog()
        return mapped

    def _update_credential(self, payload: dict[str, Any]) -> Any:
        return self.controller.update_credential(str(payload.get("id", "")), payload)

    def _prompt_credential(self, payload: dict[str, Any]) -> Any:
        """Секрет вводится вне WebEngine и не сериализуется в JavaScript."""
        result: dict[str, Any] = {}
        error: list[Exception] = []
        done = threading.Event()

        self.secret_prompt.emit(dict(payload), result, (error, done))
        if not done.wait(300):
            raise RuntimeError("Диалог ввода API-ключа закрыт по таймауту.")
        if error:
            raise error[0]
        credential = result.get("credential")
        if credential is None:
            return {"cancelled": True}
        if credential.get("auth_type") == "azure_entra_client_credentials":
            return credential
        try:
            discovery = self.controller.discover_models(credential["id"], complete=False)
            failure = discovery.get(credential["id"], {}).get("error")
            if failure:
                credential["model_discovery_error"] = failure
        except Exception as exc:
            credential["model_discovery_error"] = self._safe_error(exc)
        return credential

    def _show_secret_prompt(self, payload: dict, result: dict, context: object) -> None:
        error, done = context
        value = ""
        try:
            provider_label = ""
            provider_id = str(payload.get("provider_id", ""))
            if provider_id:
                try:
                    provider = self.controller.get_registry().get_provider(provider_id)
                    try:
                        host = urllib.parse.urlsplit(str(provider.get("base_url", ""))).hostname or "не определён"
                    except ValueError:
                        host = "не определён"
                    provider_name = redact_secrets(str(provider.get("name", "")), [])
                    provider_label = f"\n\nПровайдер: {provider_name}\nДомен: {host}"
                except Exception:
                    provider_label = ""
            value, accepted = QInputDialog.getText(
                self.window,
                "Заменить Azure Entra Client Secret" if payload.get("replace")
                and payload.get("auth_type") == "azure_entra_client_credentials" else (
                    "Заменить API Key" if payload.get("replace") else (
                    "Azure Entra Client Secret" if payload.get("auth_type") == "azure_entra_client_credentials"
                    else "Новый API Key"
                    )
                ),
                ("Client Secret сохранится только в Windows Credential Manager:" + provider_label)
                if payload.get("auth_type") == "azure_entra_client_credentials"
                else "Ключ сохранится только в Windows Credential Manager:" + provider_label,
                QLineEdit.Password,
            )
            if accepted:
                if payload.get("replace"):
                    update = {k: v for k, v in payload.items() if k not in {"replace", "api_key"}}
                    result["credential"] = self.controller.update_credential(
                        str(payload.get("id", "")), {**update, "api_key": value}
                    )
                else:
                    if payload.get("auth_type") == "azure_entra_client_credentials":
                        result["credential"] = self.controller.create_azure_oauth_credential(
                            {**payload, "client_secret": value}
                        )
                    else:
                        result["credential"] = self.controller.create_credential(
                            {**payload, "api_key": value}
                        )
        except Exception as exc:
            error.append(exc)
        finally:
            value = ""
            done.set()

    def _scheduled_discovery(self) -> None:
        """Первичное и суточное обнаружение моделей; сетевые операции в QRunnable."""
        try:
            self.controller.get_registry()
            if not self.controller.get_registry().list_credentials():
                return
            saved = json.loads(self._discovery_file.read_text(encoding="utf-8")) if self._discovery_file.exists() else {}
            last = float(saved.get("last_attempt", 0))
            now = time.time()
            interval_hours = self.controller.load_settings().discovery_interval_hours
            if now - last < max(1, int(interval_hours)) * 60 * 60:
                return
            self._discovery_file.parent.mkdir(parents=True, exist_ok=True)
            temp = self._discovery_file.with_suffix(".tmp")
            temp.write_text(json.dumps({"last_attempt": now}), encoding="utf-8")
            temp.replace(self._discovery_file)
        except Exception as exc:
            self.notice.emit("WARN", self._safe_error(exc))
            return

        def discovered(result):
            failures = [self.controller.get_registry().get_credential(cid)["name"]
                        for cid, value in result.items() if isinstance(value, dict) and value.get("error")]
            if failures:
                self.notice.emit("WARN", "Не удалось обновить модели для части ключей: " + ", ".join(failures))
            self.refresh()

        self.runner.submit(lambda: self.controller.discover_models(complete=True), on_success=discovered,
                           on_error=lambda error: self.notice.emit("ERROR", self._safe_error(RuntimeError(error))))

    def _delete_credential(self, payload: dict[str, Any]) -> Any:
        return self.controller.delete_credential(str(payload.get("id", "")))

    def _check_credential(self, payload: dict[str, Any]) -> Any:
        return self.controller.check_credential(str(payload.get("id", "")))

    def _discover(self, payload: dict[str, Any]) -> Any:
        return self.controller.discover_models(str(payload.get("credential_id", "")) or None)

    def _rename_model(self, payload: dict[str, Any]) -> Any:
        return self.controller.get_registry().rename_model(str(payload.get("id", "")), str(payload.get("name", "")))

    def _manual_model(self, payload: dict[str, Any]) -> Any:
        model_id = str(payload.get("model_id", "")).strip()
        if not model_id:
            raise ValueError("Укажите реальный Model ID.")
        return self.controller.get_registry().discover_models(
            str(payload.get("credential_id", "")), [model_id], complete=False
        )
