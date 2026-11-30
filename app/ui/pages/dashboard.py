from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.ui.pages.base import BasePage
from app.ui.theme import make_card
from app.ui.workers import TaskRunner


class DashboardPage(BasePage):
    title = "Dashboard"
    subtitle = "Состояние локального LiteLLM Proxy"

    def build(self) -> None:
        header = QVBoxLayout()
        title = QLabel(self.title)
        title.setObjectName("PageTitle")
        header.addWidget(title)
        subtitle = QLabel(self.subtitle)
        subtitle.setObjectName("Hint")
        header.addWidget(subtitle)
        self._root.addLayout(header)

        grid = QGridLayout()
        grid.setSpacing(14)
        self._root.addLayout(grid)

        # Карточка статуса
        status_card, status_layout = make_card("Статус сервера")
        self.status_label = QLabel("Остановлен")
        self.status_label.setObjectName("StatusWarn")
        status_layout.addWidget(self.status_label)

        self.pid_label = QLabel("PID: —")
        self.pid_label.setObjectName("Hint")
        status_layout.addWidget(self.pid_label)

        self.uptime_label = QLabel("Время работы: —")
        self.uptime_label.setObjectName("Hint")
        status_layout.addWidget(self.uptime_label)

        self.health_label = QLabel("Проверка: —")
        self.health_label.setObjectName("Hint")
        status_layout.addWidget(self.health_label)

        buttons = QHBoxLayout()
        self.start_btn = QPushButton("Запустить")
        self.start_btn.setObjectName("Success")
        self.start_btn.clicked.connect(self.on_start)

        self.stop_btn = QPushButton("Остановить")
        self.stop_btn.setObjectName("Danger")
        self.stop_btn.clicked.connect(self.on_stop)

        self.restart_btn = QPushButton("Перезапустить")
        self.restart_btn.setObjectName("Primary")
        self.restart_btn.clicked.connect(self.on_restart)

        buttons.addWidget(self.start_btn)
        buttons.addWidget(self.stop_btn)
        buttons.addWidget(self.restart_btn)
        buttons.addStretch()
        status_layout.addLayout(buttons)
        grid.addWidget(status_card, 0, 0)

        # Карточка адреса API
        api_card, api_layout = make_card("Адрес API")
        self.api_label = QLabel("—")
        self.api_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        api_layout.addWidget(self.api_label)

        self.models_label = QLabel("Модели для клиента: —")
        self.models_label.setObjectName("Hint")
        api_layout.addWidget(self.models_label)

        self.routes_count_label = QLabel("Подключений: 0")
        self.routes_count_label.setObjectName("Hint")
        api_layout.addWidget(self.routes_count_label)

        copy_btn = QPushButton("Скопировать адрес")
        copy_btn.clicked.connect(self.copy_address)
        api_layout.addWidget(copy_btn)
        grid.addWidget(api_card, 0, 1)

        # Карточка master key
        key_card, key_layout = make_card("Master key (Windows Credential Manager)")
        self.key_label = QLabel("Скрыт")
        self.key_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        key_layout.addWidget(self.key_label)

        hint = QLabel(
            "Ключ хранится только в Windows Credential Manager и никогда не попадает "
            "в YAML/JSON/логи."
        )
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        key_layout.addWidget(hint)

        key_buttons = QHBoxLayout()
        show_btn = QPushButton("Показать")
        show_btn.clicked.connect(self.toggle_key)
        copy_btn2 = QPushButton("Скопировать")
        copy_btn2.clicked.connect(self.copy_key)
        regen_btn = QPushButton("Сгенерировать новый")
        regen_btn.setObjectName("Danger")
        regen_btn.clicked.connect(self.regenerate_key)
        key_buttons.addWidget(show_btn)
        key_buttons.addWidget(copy_btn2)
        key_buttons.addWidget(regen_btn)
        key_buttons.addStretch()
        key_layout.addLayout(key_buttons)
        grid.addWidget(key_card, 1, 0)

        # Карточка хранилища
        store_card, store_layout = make_card("Хранилище секретов")
        self.storage_label = QLabel("—")
        store_layout.addWidget(self.storage_label)
        note = QLabel(
            "Все API-ключи провайдеров лежат в Credential Manager Windows. "
            "В конфигурации сохраняются только ссылки вида os.environ/ROUTE_KEY_XXXX."
        )
        note.setObjectName("Hint")
        note.setWordWrap(True)
        store_layout.addWidget(note)
        grid.addWidget(store_card, 1, 1)

        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        self._root.addStretch()

        self._key_visible = False
        self.runner = TaskRunner(self)

    # ---------- обновление ----------
    def refresh(self) -> None:
        server = self.controller.server
        settings = self.controller.load_settings()
        state = server.state
        self.status_label.setText(state)
        if state == "Работает":
            self.status_label.setObjectName("StatusOk")
        elif state in ("Ошибка",):
            self.status_label.setObjectName("StatusBad")
        else:
            self.status_label.setObjectName("StatusWarn")
        self.status_label.style().unpolish(self.status_label)
        self.status_label.style().polish(self.status_label)

        pid = server.pid
        self.pid_label.setText(f"PID: {pid}" if pid else "PID: —")

        started = server.started_at
        if started and server.state == "Работает":
            from datetime import datetime

            delta = datetime.now() - started
            seconds = int(delta.total_seconds())
            self.uptime_label.setText(f"Время работы: {seconds // 60} мин {seconds % 60} с")
        else:
            self.uptime_label.setText("Время работы: —")

        self.api_label.setText(server.api_address(settings))
        try:
            routes = self.controller.list_routes()
        except Exception:
            routes = []
        active = [r for r in routes if r.enabled]
        aliases = sorted({r.model_alias for r in active})
        self.models_label.setText(
            "Модели для клиента: " + (", ".join(aliases) if aliases else "—")
        )
        self.routes_count_label.setText(
            f"Подключений: {len(active)} активных / {len(routes)} всего"
        )

        try:
            self.storage_label.setText(
                f"Backend keyring: {self.controller.secrets.verify_backend()}"
            )
        except Exception as exc:
            self.storage_label.setText(f"Ошибка хранилища: {exc}")

        running = server.state == "Работает"
        starting = server.state == "Запускается"
        busy = self.runner.active_count > 0
        self.start_btn.setEnabled(not running and not starting and not busy)
        self.stop_btn.setEnabled((running or starting) and not busy)
        self.restart_btn.setEnabled(bool(active) and not busy)

    # ---------- действия ----------
    def on_start(self) -> None:
        self._submit_server_action(self.controller.start_server, "запуске")

    def on_stop(self) -> None:
        self._submit_server_action(self.controller.stop_server, "остановке")

    def on_restart(self) -> None:
        self._submit_server_action(self.controller.restart_server, "перезапуске")

    def _submit_server_action(self, fn, action: str) -> None:
        if self.runner.active_count:
            self.show_info("Дождитесь завершения текущей операции с сервером.")
            return
        self._set_busy(True)

        def done(_result) -> None:
            self._set_busy(False)
            self.refresh()

        def failed(message: str) -> None:
            self._set_busy(False)
            self.refresh()
            self.show_error(f"Ошибка при {action} LiteLLM: {message}")

        self.runner.submit(fn, on_success=done, on_error=failed)

    def _set_busy(self, busy: bool) -> None:
        self.start_btn.setEnabled(False)
        self.stop_btn.setEnabled(False)
        self.restart_btn.setEnabled(False)
        self.health_label.setText(
            "Проверка: выполняется операция с сервером..."
            if busy
            else "Проверка: —"
        )

    def copy_address(self) -> None:
        from PySide6.QtWidgets import QApplication

        settings = self.controller.load_settings()
        QApplication.clipboard().setText(self.controller.server.api_address(settings))
        self.show_info("Адрес API скопирован в буфер обмена.")

    def toggle_key(self) -> None:
        self._key_visible = not getattr(self, "_key_visible", False)
        if self._key_visible:
            try:
                self.key_label.setText(self.controller.master_key())
            except Exception as exc:
                self.key_label.setText(f"Ошибка: {exc}")
        else:
            self.key_label.setText("Скрыт")

    def copy_key(self) -> None:
        from PySide6.QtWidgets import QApplication

        try:
            QApplication.clipboard().setText(self.controller.master_key())
            self.show_info("Master key скопирован в буфер обмена.")
        except Exception as exc:
            self.show_error(str(exc))

    def regenerate_key(self) -> None:
        from PySide6.QtWidgets import QMessageBox

        answer = QMessageBox.question(
            self,
            "Подтверждение",
            "Сгенерировать новый master key? Старый ключ перестанет работать.",
        )
        if answer != QMessageBox.Yes:
            return
        try:
            self.controller.regenerate_master_key()
            self._key_visible = False
            self.key_label.setText("Скрыт")
            self.show_info("Новый master key создан в Windows Credential Manager.")
        except Exception as exc:
            self.show_error(str(exc))
