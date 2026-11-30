"""Нативное окно Qt с локальным Stitch UI и строго ограниченным WebChannel."""
from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, QUrl, Qt, Signal
from PySide6.QtGui import QCloseEvent, QIcon
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import (
    QWebEnginePage, QWebEngineSettings, QWebEngineUrlRequestJob,
    QWebEngineUrlScheme, QWebEngineUrlSchemeHandler,
)
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QMainWindow

from app.ui.web_bridge import WebBridge
from app.ui.window_chrome import app_icon_path, is_titlebar_drag_point, is_titlebar_toggle_point
from app.ui.workers import TaskRunner

_APP_SCHEME_REGISTERED = False


def register_app_scheme() -> bool:
    """Зарегистрировать ограниченную схему до создания QApplication."""
    global _APP_SCHEME_REGISTERED
    if _APP_SCHEME_REGISTERED:
        return True
    from PySide6.QtCore import QCoreApplication
    if QCoreApplication.instance() is not None:
        return False
    scheme = QWebEngineUrlScheme(b"apirouter")
    scheme.setSyntax(QWebEngineUrlScheme.Syntax.HostAndPort)
    scheme.setFlags(
        QWebEngineUrlScheme.Flag.SecureScheme
        | QWebEngineUrlScheme.Flag.LocalScheme
        | QWebEngineUrlScheme.Flag.CorsEnabled
    )
    QWebEngineUrlScheme.registerScheme(scheme)
    _APP_SCHEME_REGISTERED = True
    return True


class AppResourceHandler(QWebEngineUrlSchemeHandler):
    """Схема отдаёт только перечисленные статические файлы из app/web."""
    _types = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
              ".js": "text/javascript; charset=utf-8", ".png": "image/png",
              ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".svg": "image/svg+xml",
              ".woff": "font/woff", ".woff2": "font/woff2", ".ttf": "font/ttf",
              ".txt": "text/plain; charset=utf-8"}

    def __init__(self, root: Path, parent=None):
        super().__init__(parent)
        self.root = root.resolve()
        self._devices = {}
        self.overrides: dict[str, bytes] = {}

    def requestStarted(self, job):
        url = job.requestUrl()
        try:
            if url.host() != "router":
                raise ValueError("Неверный host ресурса")
            target = (self.root / url.path().lstrip("/")).resolve()
            if not target.is_relative_to(self.root) or target.suffix.lower() not in self._types:
                raise ValueError("Ресурс запрещён")
            payload = self.overrides.get(target.name, target.read_bytes())
            device = QBuffer(job)
            device.setData(payload)
            device.open(QIODevice.OpenModeFlag.ReadOnly)
            key = id(job)
            self._devices[key] = device
            job.destroyed.connect(lambda _obj=None, k=key: self._devices.pop(k, None))
            job.reply(self._types[target.suffix.lower()].encode("ascii"), device)
        except (OSError, ValueError):
            job.fail(QWebEngineUrlRequestJob.Error.RequestDenied)


class LocalOnlyPage(QWebEnginePage):
    console_error = Signal(str)

    def __init__(self, root: Path, parent=None):
        super().__init__(parent)
        self._root = root.resolve()

    def acceptNavigationRequest(self, url, navigation_type, is_main_frame):
        if url.scheme() == "apirouter":
            return url.host() == "router"
        if url.isLocalFile():
            try:
                return Path(url.toLocalFile()).resolve().is_relative_to(self._root)
            except (OSError, ValueError):
                return False
        return False

    def javaScriptConsoleMessage(self, level, message, line_number, source_id):
        if level == QWebEnginePage.JavaScriptConsoleMessageLevel.ErrorMessageLevel:
            self.console_error.emit(f"JavaScript: {message} (строка {line_number})")


class RouterWebView(QWebEngineView):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self._drag_global_origin = None
        self._drag_window_origin = None

    def mousePressEvent(self, event):
        point = event.position()
        if event.button() == Qt.MouseButton.LeftButton and is_titlebar_drag_point(
                point.x(), point.y(), self.width()):
            self._drag_global_origin = event.globalPosition().toPoint()
            self._drag_window_origin = self.window.frameGeometry().topLeft()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if (self._drag_global_origin is not None
                and event.buttons() & Qt.MouseButton.LeftButton):
            current = event.globalPosition().toPoint()
            delta = current - self._drag_global_origin
            if delta.manhattanLength() >= 4:
                self.window.move(self._drag_window_origin + delta)
                event.accept()
                return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self._drag_global_origin = None
        self._drag_window_origin = None
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event):
        point = event.position()
        if (event.button() == Qt.MouseButton.LeftButton
                and is_titlebar_toggle_point(point.x(), point.y(), self.width())):
            self._drag_global_origin = None
            self._drag_window_origin = None
            self.window.toggle_maximized()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)


class WebWindow(QMainWindow):
    def __init__(self, controller, root: Path, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.root = Path(root).resolve()
        self._closing = False
        self._shutdown_complete = False
        self._maximized = False
        self.setWindowTitle("Astra API — API Router")
        self.setWindowIcon(QIcon(str(app_icon_path())))
        self.setMinimumSize(900, 620)
        self.resize(1280, 820)
        self.setWindowFlags(Qt.Window | Qt.FramelessWindowHint)
        self.view = RouterWebView(self)
        self.setCentralWidget(self.view)
        if getattr(sys, "frozen", False):
            web_root = Path(sys._MEIPASS) / "app" / "web"
        else:
            web_root = Path(__file__).resolve().parents[1] / "web"
        self.page = LocalOnlyPage(web_root, self.view)
        self.view.setPage(self.page)
        self._scheme_handler = AppResourceHandler(web_root, self.page.profile())
        self.page.profile().installUrlSchemeHandler(b"apirouter", self._scheme_handler)
        settings = self.page.settings()
        settings.setAttribute(QWebEngineSettings.LocalContentCanAccessRemoteUrls, False)
        settings.setAttribute(QWebEngineSettings.LocalContentCanAccessFileUrls, False)
        settings.setAttribute(QWebEngineSettings.JavascriptCanOpenWindows, False)
        settings.setAttribute(QWebEngineSettings.JavascriptCanAccessClipboard, False)
        settings.setAttribute(QWebEngineSettings.PluginsEnabled, False)
        settings.setAttribute(QWebEngineSettings.FullScreenSupportEnabled, False)
        self.bridge = WebBridge(controller, self)
        self.bridge.window = self
        self.bridge.start_background_tasks()
        self.page.console_error.connect(lambda message: self.bridge.notice.emit("ERROR", message))
        channel = QWebChannel(self.page)
        channel.registerObject("backend", self.bridge)
        self.page.setWebChannel(channel)
        self._channel = channel
        page_url = (QUrl("apirouter://router/index.html") if _APP_SCHEME_REGISTERED
                    else QUrl.fromLocalFile(str(web_root / "index.html")))
        self.view.load(page_url)
        self._shutdown_runner = TaskRunner(self)

    def toggle_maximized(self):
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._shutdown_complete:
            event.accept()
            return
        event.ignore()
        if self._closing:
            return
        self._closing = True
        self.bridge.shutdown_background()

        def done(_result=None):
            self._shutdown_complete = True
            self.close()

        def failed(_message):
            # Повторяем штатное завершение; RouterServer.shutdown сам подавляет
            # ошибки завершения процесса и не оставляет дочерний Proxy жить.
            done()

        def shutdown_all():
            self.bridge.shutdown_local_assistant()
            self.controller.shutdown()

        self._shutdown_runner.submit(shutdown_all, on_success=done, on_error=failed)
