from __future__ import annotations

from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from app.core.models import ROUTING_STRATEGIES
from app.ui.pages.base import BasePage
from app.ui.theme import make_card


def gray_brush():
    from PySide6.QtGui import QBrush, QColor

    return QBrush(QColor("#94a3b8"))


class RoutingPage(BasePage):
    title = "Routing"
    subtitle = "Балансировка, ручной выбор и отключение подключений"

    def build(self) -> None:
        header = QVBoxLayout()
        title = QLabel(self.title)
        title.setObjectName("PageTitle")
        header.addWidget(title)
        subtitle = QLabel(self.subtitle)
        subtitle.setObjectName("Hint")
        header.addWidget(subtitle)
        self._root.addLayout(header)

        strategy_card, strategy_layout = make_card("Стратегия маршрутизации")
        row = QHBoxLayout()
        self.strategy_combo = QComboBox()
        for key, label in ROUTING_STRATEGIES.items():
            self.strategy_combo.addItem(label, key)
        self.strategy_combo.currentIndexChanged.connect(self._on_strategy_changed)
        row.addWidget(QLabel("Режим:"))
        row.addWidget(self.strategy_combo, 1)

        self.manual_combo = QComboBox()
        self.manual_combo.currentIndexChanged.connect(self._on_manual_changed)
        row.addWidget(QLabel("Ручной выбор:"))
        row.addWidget(self.manual_combo, 1)
        strategy_layout.addLayout(row)

        self.auto_check = QCheckBox(
            "Использовать автоматическую балансировку всех включённых подключений"
        )
        self.auto_check.toggled.connect(self._on_manual_changed)
        strategy_layout.addWidget(self.auto_check)

        apply_btn = QPushButton("Применить стратегию")
        apply_btn.setObjectName("Primary")
        apply_btn.clicked.connect(self._apply_strategy)
        strategy_layout.addWidget(apply_btn)
        self._root.addWidget(strategy_card)

        card, card_layout = make_card("Подключения")
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(
            ["Провайдер", "Модель", "Алиас", "Включено", "Состояние"]
        )
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        card_layout.addWidget(self.table)

        buttons = QHBoxLayout()
        enable_btn = QPushButton("Включить выбранное")
        enable_btn.setObjectName("Success")
        enable_btn.clicked.connect(lambda: self._set_enabled(True))
        disable_btn = QPushButton("Отключить выбранное")
        disable_btn.setObjectName("Danger")
        disable_btn.clicked.connect(lambda: self._set_enabled(False))
        buttons.addWidget(enable_btn)
        buttons.addWidget(disable_btn)
        buttons.addStretch()
        card_layout.addLayout(buttons)

        self.status_label = QLabel("")
        self.status_label.setObjectName("Hint")
        self.status_label.setWordWrap(True)
        card_layout.addWidget(self.status_label)
        self._root.addWidget(card)
        self._root.addStretch()

    def refresh(self) -> None:
        settings = self.controller.load_settings()
        try:
            routes = self.controller.list_routes()
        except Exception as exc:
            self.show_error(str(exc))
            return

        index = self.strategy_combo.findData(settings.routing_strategy)
        if index >= 0:
            self.strategy_combo.blockSignals(True)
            self.strategy_combo.setCurrentIndex(index)
            self.strategy_combo.blockSignals(False)

        self.manual_combo.blockSignals(True)
        self.manual_combo.clear()
        self.manual_combo.addItem("Автоматически (все включённые)", "")
        for item in routes:
            if item.enabled:
                self.manual_combo.addItem(
                    f"{item.provider}: {item.litellm_model}", item.env_name
                )
        manual_index = self.manual_combo.findData(settings.manual_route_env)
        self.manual_combo.setCurrentIndex(manual_index if manual_index >= 0 else 0)
        self.manual_combo.blockSignals(False)

        self.auto_check.blockSignals(True)
        self.auto_check.setChecked(not settings.manual_route_env)
        self.auto_check.blockSignals(False)

        self.table.setRowCount(len(routes))
        for row_index, item in enumerate(routes):
            values = [
                item.provider,
                item.litellm_model,
                item.model_alias,
                "Да" if item.enabled else "Нет",
                "Активно" if item.enabled else "Отключено",
            ]
            for column, value in enumerate(values):
                cell = QTableWidgetItem(value)
                if column == 4 and not item.enabled:
                    cell.setForeground(gray_brush())
                self.table.setItem(row_index, column, cell)

    def _selected_env(self):
        row = self.table.currentRow()
        routes = self.controller.list_routes()
        if row < 0 or row >= len(routes):
            self.show_info("Сначала выберите подключение в таблице.")
            return None
        return routes[row].env_name

    def _set_enabled(self, enabled: bool) -> None:
        env_name = self._selected_env()
        if env_name is None:
            return
        try:
            self.controller.set_route_enabled(env_name, enabled)
        except Exception as exc:
            self.show_error(str(exc))
            return
        self.status_label.setText(
            f"Подключение {'включено' if enabled else 'отключено'}; config.yaml пересобран."
        )
        self.refresh()
        self.controller.bus.routes_changed.emit()

    def _on_strategy_changed(self) -> None:
        strategy = ROUTING_STRATEGIES.get(self.strategy_combo.currentData(), "")
        self.status_label.setText(f"Стратегия: {strategy} (нажмите «Применить стратегию»)")

    def _on_manual_changed(self) -> None:
        env_name = self.manual_combo.currentData() or ""
        if self.auto_check.isChecked():
            env_name = ""
        current = self.manual_combo.currentText() if env_name else "автоматически"
        self.status_label.setText(
            f"Ручной выбор: {current} (нажмите «Применить стратегию»)"
        )

    def _apply_strategy(self) -> None:
        settings = self.controller.load_settings()
        settings.routing_strategy = self.strategy_combo.currentData()
        env_name = self.manual_combo.currentData() or ""
        if self.auto_check.isChecked():
            env_name = ""
        settings.manual_route_env = env_name
        try:
            self.controller.save_settings(settings)
        except Exception as exc:
            self.show_error(str(exc))
            return
        self.status_label.setText(
            "Настройки маршрутизации сохранены и применены к config.yaml."
        )
        self.controller.bus.settings_changed.emit()
