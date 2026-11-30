from __future__ import annotations

import re

from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
)

from app.ui.pages.base import BasePage
from app.ui.theme import make_card

ACCESS_RE = re.compile(
    r'"(?P<method>[A-Z]+)\s+(?P<path>[^"\s]+)[^"]*"\s+(?P<status>\d{3})'
)


class LogsPage(BasePage):
    title = "Logs"
    subtitle = "Ошибки, состояние подключений и история запросов"

    def build(self) -> None:
        header = QHBoxLayout()
        title_box = QVBoxLayout()
        title = QLabel(self.title)
        title.setObjectName("PageTitle")
        title_box.addWidget(title)
        subtitle = QLabel(self.subtitle)
        subtitle.setObjectName("Hint")
        title_box.addWidget(subtitle)
        header.addLayout(title_box)
        header.addStretch()

        self.filter_edit = QLineEdit()
        self.filter_edit.setPlaceholderText("Фильтр по тексту...")
        self.filter_edit.textChanged.connect(self._apply_filter)
        header.addWidget(self.filter_edit)

        clear_btn = QPushButton("Очистить")
        clear_btn.clicked.connect(self.on_clear)
        header.addWidget(clear_btn)

        save_btn = QPushButton("Сохранить в файл")
        save_btn.clicked.connect(self.on_save)
        header.addWidget(save_btn)
        self._root.addLayout(header)

        self.tabs = QTabWidget()
        self._root.addWidget(self.tabs)

        log_card, log_layout = make_card()
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumBlockCount(5000)
        log_layout.addWidget(self.log_view)
        self.tabs.addTab(log_card, "Журнал сервера")

        err_card, err_layout = make_card()
        self.error_view = QPlainTextEdit()
        self.error_view.setReadOnly(True)
        self.error_view.setMaximumBlockCount(2000)
        err_layout.addWidget(self.error_view)
        self.tabs.addTab(err_card, "Ошибки")

        conn_card, conn_layout = make_card()
        self.conn_table = QTableWidget(0, 4)
        self.conn_table.setHorizontalHeaderLabels(
            ["Подключение", "Модель", "Статус", "Последняя ошибка"]
        )
        self.conn_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.conn_table.verticalHeader().setVisible(False)
        self.conn_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        conn_layout.addWidget(self.conn_table)
        self.tabs.addTab(conn_card, "Состояние подключений")

        hist_card, hist_layout = make_card()
        self.history_table = QTableWidget(0, 4)
        self.history_table.setHorizontalHeaderLabels(
            ["Время", "Метод", "Путь", "Код"]
        )
        self.history_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.history_table.verticalHeader().setVisible(False)
        self.history_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        hist_layout.addWidget(self.history_table)
        self.tabs.addTab(hist_card, "История запросов")

        self._all_log_lines: list[str] = []
        self._log_version = -1
        self._displayed: list[str] = []

    def append_log(self, level: str, text: str) -> None:
        line = f"[{level}] {text}"
        server = getattr(self.controller, "server", None)
        version = getattr(server, "log_version", None)
        if server is not None and version is not None and self._log_version >= 0:
            # Строка уже лежит в буфере сервера; не дублируем её локально.
            self._all_log_lines = list(server.log_lines())
            self._log_version = version
            self._render_log_view()
        else:
            if server is not None and version is not None:
                self._log_version = version - 1
            self._all_log_lines.append(line)
            if len(self._all_log_lines) > 5000:
                del self._all_log_lines[:1000]
            if self._matches_filter(line):
                self.log_view.appendPlainText(line)
                self._displayed.append(line)
                if len(self._displayed) > 5000:
                    del self._displayed[:1000]
        self._update_history(text)

    def _update_history(self, text: str) -> None:
        match = ACCESS_RE.search(text)
        if not match:
            return
        from datetime import datetime

        self.history_table.insertRow(0)
        stamp = datetime.now().strftime("%H:%M:%S")
        values = [
            stamp,
            match.group("method"),
            match.group("path"),
            match.group("status"),
        ]
        for column, value in enumerate(values):
            self.history_table.setItem(0, column, QTableWidgetItem(value))
        if self.history_table.rowCount() > 500:
            self.history_table.removeRow(self.history_table.rowCount() - 1)

    def refresh(self) -> None:
        server = self.controller.server
        version = getattr(server, "log_version", None)
        changed = (
            version != self._log_version
            if version is not None
            else len(server.log_lines()) != len(self._all_log_lines)
        )
        if changed:
            self._all_log_lines = list(server.log_lines())
            self._log_version = version
            known = set(self._displayed)
            for line in self._all_log_lines:
                if line not in known and self._matches_filter(line):
                    self.log_view.appendPlainText(line)
                    self._displayed.append(line)
            if len(self._displayed) > 5000:
                del self._displayed[:1000]
        self.error_view.setPlainText("\n".join(server.error_lines()))

        try:
            routes = self.controller.list_routes()
        except Exception:
            routes = []
        self.conn_table.setRowCount(len(routes))
        for row, item in enumerate(routes):
            has_key = self.controller.has_secret(item.env_name)
            state = (
                "Готов" if (item.enabled and has_key) else
                ("Отключён" if not item.enabled else "Нет ключа")
            )
            values = [
                f"{item.provider} ({item.env_name})",
                item.litellm_model,
                state,
                "—" if has_key else "Ключ не найден в Credential Manager",
            ]
            for column, value in enumerate(values):
                self.conn_table.setItem(row, column, QTableWidgetItem(value))

    def _apply_filter(self, _needle: str) -> None:
        self._render_log_view()

    def _matches_filter(self, line: str) -> bool:
        needle = self.filter_edit.text().strip().lower()
        return not needle or needle in line.lower()

    def _render_log_view(self) -> None:
        self._displayed = [
            line for line in self._all_log_lines if self._matches_filter(line)
        ]
        self.log_view.setPlainText("\n".join(self._displayed))

    def on_clear(self) -> None:
        clear = getattr(self.controller.server, "clear_logs", None)
        if callable(clear):
            clear()
        self._all_log_lines.clear()
        self._displayed.clear()
        self.log_view.clear()
        self.error_view.clear()
        self.history_table.setRowCount(0)
        self._log_version = getattr(self.controller.server, "log_version", 0)

    def on_save(self) -> None:
        from PySide6.QtWidgets import QFileDialog

        path, _ = QFileDialog.getSaveFileName(
            self, "Сохранить журнал", "router-logs.txt", "Текстовые файлы (*.txt)"
        )
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("\n".join(self._all_log_lines))
        except Exception as exc:
            self.show_error(f"Не удалось сохранить журнал: {exc}")
            return
        self.show_info(f"Журнал сохранён: {path}")
