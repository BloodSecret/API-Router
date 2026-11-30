from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.ui.pages.dashboard import DashboardPage
from app.ui.pages.logs import LogsPage
from app.ui.pages.models import ModelsPage
from app.ui.pages.providers import ProvidersPage
from app.ui.pages.routing import RoutingPage
from app.ui.pages.settings import SettingsPage
from app.ui.workers import TaskRunner


class MainWindow(QMainWindow):
    NAV_ITEMS = [
        ("Dashboard", "●"),
        ("Providers", "◆"),
        ("Models", "■"),
        ("Routing", "»"),
        ("Logs", "≡"),
        ("Settings", "⚙"),
    ]

    def __init__(self, controller) -> None:
        super().__init__()
        self.controller = controller
        self.setWindowTitle("SelfCharm API Router")
        self.resize(1180, 760)
        self.setMinimumSize(980, 640)

        central = QWidget()
        self.setCentralWidget(central)
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(210)
        side_layout = QVBoxLayout(sidebar)
        side_layout.setContentsMargins(14, 18, 14, 14)
        side_layout.setSpacing(6)

        brand = QLabel("SELFCHARM")
        brand.setStyleSheet("font-weight: 700; font-size: 15px; letter-spacing: 1px;")
        side_layout.addWidget(brand)
        brand2 = QLabel("API Router")
        brand2.setObjectName("Hint")
        side_layout.addWidget(brand2)
        side_layout.addSpacing(16)

        self.nav = QListWidget()
        self.nav.setFrameShape(QFrame.NoFrame)
        self.nav.setStyleSheet(
            """
            QListWidget { background: transparent; border: none; }
            QListWidget::item {
                padding: 9px 10px;
                border-radius: 6px;
                color: #94a3b8;
            }
            QListWidget::item:hover { background: #1d2430; color: #e6ebf2; }
            QListWidget::item:selected {
                background: #4f8cff;
                color: #ffffff;
                font-weight: 600;
            }
            """
        )
        for name, icon in self.NAV_ITEMS:
            self.nav.addItem(QListWidgetItem(f"{icon}   {name}"))
        self.nav.currentRowChanged.connect(self._on_nav)
        side_layout.addWidget(self.nav)
        side_layout.addStretch()

        self.side_status = QLabel("Остановлен")
        self.side_status.setObjectName("Hint")
        self.side_status.setWordWrap(True)
        side_layout.addWidget(self.side_status)
        root.addWidget(sidebar)

        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)

        self.pages = [
            DashboardPage(controller),
            ProvidersPage(controller),
            ModelsPage(controller),
            RoutingPage(controller),
            LogsPage(controller),
            SettingsPage(controller),
        ]
        for page in self.pages:
            page.build()
            self.stack.addWidget(page)

        self.controller.bus.log_message.connect(self._on_log)
        self.controller.bus.state_changed.connect(self._on_state)
        self.controller.bus.routes_changed.connect(self._on_routes_changed)
        self.controller.bus.settings_changed.connect(self._on_settings_changed)

        self.nav.setCurrentRow(0)

        self.status = self.statusBar()
        self.status.showMessage("Готово")

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(1000)

        self._closing = False
        self.runner = TaskRunner(self)

    def _on_nav(self, row: int) -> None:
        if 0 <= row < len(self.pages):
            self.stack.setCurrentIndex(row)
            self.pages[row].refresh()

    def _on_log(self, level: str, text: str) -> None:
        logs_page = self.pages[4]
        logs_page.append_log(level, text)

    def _on_state(self, state: str) -> None:
        self.side_status.setText(f"Сервер: {state}")
        self.pages[0].refresh()
        self.status.showMessage(f"Состояние сервера: {state}")

    def _on_routes_changed(self) -> None:
        for page in self.pages:
            if hasattr(page, "refresh"):
                try:
                    page.refresh()
                except Exception:
                    pass

    def _on_settings_changed(self) -> None:
        for page in self.pages:
            if hasattr(page, "refresh"):
                try:
                    page.refresh()
                except Exception:
                    pass

    def _tick(self) -> None:
        current = self.stack.currentWidget()
        if current is self.pages[0]:
            self.pages[0].refresh()
        elif current is self.pages[4]:
            self.pages[4].refresh()

    def closeEvent(self, event) -> None:
        if self._closing:
            event.accept()
            return
        if self.controller.server.state in ("Работает", "Запускается"):
            answer = QMessageBox.question(
                self,
                "Завершение работы",
                "LiteLLM сейчас запущен. Остановить процесс и закрыть приложение?",
            )
            if answer != QMessageBox.Yes:
                event.ignore()
                return
        self._closing = True
        self._timer.stop()
        event.ignore()
        self.setEnabled(False)
        self.status.showMessage("Остановка LiteLLM...")

        def done(_result) -> None:
            self.close()

        def failed(message: str) -> None:
            self.setEnabled(True)
            self.status.showMessage(f"Ошибка остановки LiteLLM: {message}")
            QMessageBox.critical(self, "Ошибка", f"Не удалось остановить LiteLLM: {message}")

        self.runner.submit(self.controller.shutdown, on_success=done, on_error=failed)
