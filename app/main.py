from __future__ import annotations

import sys
import os
from pathlib import Path


def resolve_root_dir() -> Path:
    """Рабочая папка: %APPDATA% для .exe, иначе рядом с исходниками."""
    if getattr(sys, "frozen", False):
        appdata = os.environ.get("APPDATA")
        if appdata:
            root = Path(appdata) / "SelfCharm" / "API Router"
            try:
                root.mkdir(parents=True, exist_ok=True)
                return root
            except OSError:
                pass
        local = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "SelfCharm" / "API Router"
        try:
            local.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        return local
    return Path(__file__).resolve().parent.parent


def resolve_proxy_executable() -> str | None:
    """Ищет консольный Proxy-exe рядом с GUI-сборкой."""
    if not getattr(sys, "frozen", False):
        return None
    base = Path(sys.executable).resolve().parent
    for directory in (base, base.parent / "SelfCharmRouterProxy", base.parent):
        candidate = directory / "SelfCharmRouterProxy.exe"
        if candidate.exists():
            return str(candidate)
    return None


def main() -> int:
    if "--diagnose" in sys.argv:
        return _diagnose()

    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtWidgets import QApplication

    from app.core.controller import RouterController
    from app.ui.bus import AppBus
    from app.ui.main_window import MainWindow
    from app.ui.theme import apply_dark_theme

    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    app = QApplication(sys.argv)
    app.setApplicationName("SelfCharm API Router")
    apply_dark_theme(app)

    root = resolve_root_dir()
    root.mkdir(parents=True, exist_ok=True)
    bus = AppBus()
    controller = RouterController(root, log_callback=_make_log_forwarder(bus))
    controller.bus = bus

    window = MainWindow(controller)
    window.show()

    try:
        backend = controller.secrets.verify_backend()
        window.status.showMessage(f"Хранилище секретов: {backend}")
    except Exception as exc:
        # Не блокируем UI модальным окном на старте - пишем в журнал и статус.
        bus.emit_log("ERROR", f"Хранилище ключей недоступно: {exc}")
        window.status.showMessage(f"Ошибка хранилища ключей: {exc}")
        _write_startup_log(root, exc)

    settings = controller.load_settings()
    if settings.auto_start_server:
        def auto_start() -> None:
            from app.ui.workers import TaskRunner

            runner = TaskRunner(window)
            window._auto_start_runner = runner

            def failed(message: str) -> None:
                bus.emit_log("ERROR", f"Автозапуск не удался: {message}")
                _write_startup_log(root, RuntimeError(message))

            runner.submit(controller.start_server, on_error=failed)

        QTimer.singleShot(0, auto_start)

    return app.exec()


def _diagnose() -> int:
    """Диагностический режим: печатает состояние окружения и завершается."""
    import json
    import traceback

    root = resolve_root_dir()
    lines: list[str] = []

    def emit(text: str) -> None:
        lines.append(text)
        print(text)

    try:
        from app.core.controller import RouterController

        controller = RouterController(root)
        emit("frozen: %s" % getattr(sys, "frozen", False))
        emit("executable: %s" % sys.executable)
        emit("root: %s" % root)
        emit("keyring backend: %s" % controller.secrets.verify_backend())
        routes = controller.list_routes()
        emit("routes: %s" % [(r.provider, r.litellm_model, r.env_name, r.enabled) for r in routes])
        settings = controller.load_settings()
        emit("settings: %s" % settings.to_dict())
        for item in routes:
            has = controller.has_secret(item.env_name)
            emit("secret %s present: %s" % (item.env_name, has))
        from app.core.server import find_litellm_executable

        emit("litellm executable: %s" % find_litellm_executable())
        emit("config exists: %s" % (root / "config.yaml").exists())

        try:
            controller.start_server()
            emit("start_server: called")
        except Exception:
            emit("start_server raised:")
            emit(traceback.format_exc())

        import time

        for _ in range(40):
            time.sleep(1)
            if controller.server.state != "Запускается":
                break
        emit("server state: %s" % controller.server.state)
        emit("server pid: %s" % controller.server.pid)
        for line in controller.server.log_lines():
            emit("LOG: %s" % line)
        try:
            controller.stop_server()
        except Exception:
            emit(traceback.format_exc())
    except Exception:
        emit(traceback.format_exc())
    try:
        (root / "diagnose.log").write_text("\n".join(lines), encoding="utf-8")
    except Exception:
        pass
    return 0


def _write_startup_log(root: Path, exc: Exception) -> None:
    """В GUI-режиме консоли нет - пишем причину сбоя автозапуска в файл."""
    try:
        log_file = root / "startup-error.log"
        with open(log_file, "a", encoding="utf-8") as handle:
            handle.write(f"Автозапуск LiteLLM не удался: {exc}\n")
    except Exception:
        pass


def _make_log_forwarder(bus):
    def forward(level: str, text: str) -> None:
        if level == "STATE":
            bus.state_changed.emit(text)
        else:
            bus.log_message.emit(level, text)

    return forward


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except BaseException:
        import traceback

        try:
            log_file = resolve_root_dir() / "startup-error.log"
            with open(log_file, "a", encoding="utf-8") as handle:
                handle.write(traceback.format_exc() + "\n")
        except Exception:
            pass
        raise
