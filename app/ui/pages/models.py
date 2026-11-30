from __future__ import annotations

from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
)

from app.core.models import MODEL_CAPABILITY_LABELS
from app.ui.pages.base import BasePage
from app.ui.theme import make_card


class ModelsPage(BasePage):
    title = "Models"
    subtitle = "Модели, алиасы и группы совместимых моделей"

    def build(self) -> None:
        header = QVBoxLayout()
        title = QLabel(self.title)
        title.setObjectName("PageTitle")
        header.addWidget(title)
        subtitle = QLabel(self.subtitle)
        subtitle.setObjectName("Hint")
        header.addWidget(subtitle)
        self._root.addLayout(header)

        card, card_layout = make_card("Все модели")
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(
            ["Алиас", "Модель", "Провайдер", "Тип", "Активна"]
        )
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        card_layout.addWidget(self.table)
        self._root.addWidget(card)

        groups_card, groups_layout = make_card("Группы маршрутизации (алиасы)")
        self.groups = QTreeWidget()
        self.groups.setHeaderLabels(["Группа", "Тип", "Моделей в группе", "Состав"])
        self.groups.header().setSectionResizeMode(QHeaderView.Stretch)
        groups_layout.addWidget(self.groups)
        self._root.addWidget(groups_card)

        buttons = QHBoxLayout()
        self.refresh_btn = QPushButton("Обновить")
        self.refresh_btn.clicked.connect(self.refresh)
        buttons.addWidget(self.refresh_btn)
        buttons.addStretch()
        self._root.addLayout(buttons)

        hint = QLabel(
            "В одну группу попадают только совместимые модели: чат-модели не смешиваются "
            "с embedding/image/audio. При добавлении несовместимой модели приложение "
            "потребует другой алиас."
        )
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        self._root.addWidget(hint)
        self._root.addStretch()

    def refresh(self) -> None:
        try:
            routes = self.controller.list_routes()
        except Exception as exc:
            self.show_error(str(exc))
            return

        self.table.setRowCount(len(routes))
        for row, item in enumerate(routes):
            values = [
                item.model_alias,
                item.litellm_model,
                item.provider,
                MODEL_CAPABILITY_LABELS.get(item.capability, item.capability),
                "Да" if item.enabled else "Нет",
            ]
            for column, value in enumerate(values):
                self.table.setItem(row, column, QTableWidgetItem(value))

        self.groups.clear()
        groups: dict[str, list] = {}
        for item in routes:
            groups.setdefault(item.model_alias, []).append(item)
        for alias, items in sorted(groups.items()):
            capabilities = {i.capability for i in items}
            cap_label = (
                MODEL_CAPABILITY_LABELS.get(capabilities.pop(), "?")
                if len(capabilities) == 1
                else "СМЕШАНО (несовместимо)"
            )
            root = QTreeWidgetItem(
                [
                    alias,
                    cap_label,
                    str(len(items)),
                    ", ".join(f"{i.provider}: {i.litellm_model}" for i in items),
                ]
            )
            for item in items:
                child = QTreeWidgetItem(
                    [
                        item.model_alias,
                        MODEL_CAPABILITY_LABELS.get(item.capability, item.capability),
                        "вкл" if item.enabled else "выкл",
                        item.litellm_model,
                    ]
                )
                root.addChild(child)
            self.groups.addTopLevelItem(root)
        self.groups.expandAll()
