from __future__ import annotations

from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from app.core.models import MODEL_CAPABILITY_LABELS
from app.core.validator import validate_provider_key
from app.ui.pages.base import BasePage
from app.ui.theme import make_card
from app.ui.workers import TaskRunner


class RouteDialog(QDialog):
    def __init__(self, controller, parent=None, route=None) -> None:
        super().__init__(parent)
        self.controller = controller
        self.route = route
        self.setWindowTitle("Изменить подключение" if route else "Добавить подключение")
        self.setMinimumWidth(520)

        layout = QVBoxLayout(self)
        form = QFormLayout()
        form.setSpacing(10)

        self.provider_combo = QComboBox()
        for key, (name, _) in controller.provider_choices().items():
            self.provider_combo.addItem(name, key)
        form.addRow("Провайдер:", self.provider_combo)

        self.model_edit = QLineEdit()
        self.model_edit.setPlaceholderText("gpt-4o, claude-3-5-sonnet, gemini-2.0-flash ...")
        form.addRow("ID модели:", self.model_edit)

        self.base_edit = QLineEdit()
        self.base_edit.setPlaceholderText("https://host.example/v1 (для OpenAI-compatible)")
        form.addRow("Base URL:", self.base_edit)

        self.alias_edit = QLineEdit("unified")
        self.alias_edit.setPlaceholderText("unified")
        form.addRow("Алиас / группа:", self.alias_edit)

        self.key_edit = QLineEdit()
        self.key_edit.setEchoMode(QLineEdit.Password)
        self.key_edit.setPlaceholderText(
            "Оставьте пустым, чтобы не менять существующий ключ"
            if route
            else "API-ключ провайдера"
        )
        form.addRow("API-ключ:", self.key_edit)

        self.cap_label = QLabel("—")
        self.cap_label.setObjectName("Hint")
        form.addRow("Тип модели:", self.cap_label)

        layout.addLayout(form)

        self.error_label = QLabel("")
        self.error_label.setWordWrap(True)
        self.error_label.setObjectName("StatusBad")
        self.error_label.hide()
        layout.addWidget(self.error_label)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("Сохранить")
        buttons.button(QDialogButtonBox.Cancel).setText("Отмена")
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self.provider_combo.currentIndexChanged.connect(self._update_capability)
        self.model_edit.textChanged.connect(self._update_capability)
        self._update_capability()

        if route:
            self._fill(route)

    def _fill(self, route) -> None:
        for index in range(self.provider_combo.count()):
            if self.provider_combo.itemText(index) == route.provider:
                self.provider_combo.setCurrentIndex(index)
                break
        else:
            self.provider_combo.addItem(route.provider, "custom")
            self.provider_combo.setCurrentIndex(self.provider_combo.count() - 1)
        self.model_edit.setText(route.litellm_model)
        self.base_edit.setText(route.api_base)
        self.alias_edit.setText(route.model_alias)

    def _update_capability(self) -> None:
        from app.core.models import infer_model_capability

        provider_key = self.provider_combo.currentData() or "openai"
        prefix = self.controller.provider_choices().get(provider_key, ("", "openai"))[1]
        raw = self.model_edit.text().strip()
        if not raw:
            self.cap_label.setText("—")
            return
        model = raw if raw.startswith(prefix + "/") else f"{prefix}/{raw}"
        cap = infer_model_capability(model)
        self.cap_label.setText(MODEL_CAPABILITY_LABELS.get(cap, cap))

    def _on_accept(self) -> None:
        provider_key = self.provider_combo.currentData()
        model_id = self.model_edit.text().strip()
        api_base = self.base_edit.text().strip()
        alias = self.alias_edit.text().strip() or "unified"
        api_key = self.key_edit.text()

        if not model_id:
            self._show_error("ID модели не может быть пустым.")
            return
        if not self.route and not api_key.strip():
            self._show_error("Введите API-ключ провайдера.")
            return
        if provider_key == "custom" and not api_base:
            self._show_error("Для OpenAI-compatible провайдера нужен Base URL.")
            return

        try:
            if self.route:
                self.controller.update_route(
                    self.route.env_name,
                    provider_key,
                    model_id,
                    api_key if api_key.strip() else None,
                    api_base,
                    alias,
                )
            else:
                self.controller.add_route(provider_key, model_id, api_key, api_base, alias)
        except Exception as exc:
            self._show_error(str(exc))
            return
        self.accept()

    def _show_error(self, message: str) -> None:
        self.error_label.setText(message)
        self.error_label.show()


class ProvidersPage(BasePage):
    title = "Providers"
    subtitle = "API-ключи провайдеров хранятся в Windows Credential Manager"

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

        add_btn = QPushButton("Добавить подключение")
        add_btn.setObjectName("Primary")
        add_btn.clicked.connect(self.on_add)
        header.addWidget(add_btn)
        self._root.addLayout(header)

        card, card_layout = make_card()
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(
            ["Провайдер", "Модель", "Алиас", "Тип", "Ключ", "Base URL"]
        )
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        card_layout.addWidget(self.table)

        buttons = QHBoxLayout()
        self.check_btn = QPushButton("Проверить ключ")
        self.check_btn.clicked.connect(self.on_check)
        self.edit_btn = QPushButton("Изменить")
        self.edit_btn.clicked.connect(self.on_edit)
        self.remove_btn = QPushButton("Удалить")
        self.remove_btn.setObjectName("Danger")
        self.remove_btn.clicked.connect(self.on_remove)
        self.rebuild_btn = QPushButton("Пересобрать config.yaml")
        self.rebuild_btn.clicked.connect(self.on_rebuild)
        buttons.addWidget(self.check_btn)
        buttons.addWidget(self.edit_btn)
        buttons.addWidget(self.remove_btn)
        buttons.addWidget(self.rebuild_btn)
        buttons.addStretch()
        card_layout.addLayout(buttons)

        self.status_label = QLabel("")
        self.status_label.setObjectName("Hint")
        self.status_label.setWordWrap(True)
        card_layout.addWidget(self.status_label)

        self._root.addWidget(card)
        self._root.addStretch()

        self.runner = TaskRunner(self)
        self._routes: list = []

    def refresh(self) -> None:
        try:
            self._routes = self.controller.list_routes()
        except Exception as exc:
            self.status_label.setText(f"Ошибка чтения routes.json: {exc}")
            self._routes = []

        self.table.setRowCount(len(self._routes))
        for row, item in enumerate(self._routes):
            key_state = "Есть" if self.controller.has_secret(item.env_name) else "Отсутствует"
            values = [
                item.provider,
                item.litellm_model,
                item.model_alias,
                MODEL_CAPABILITY_LABELS.get(item.capability, item.capability),
                key_state,
                item.api_base or "—",
            ]
            for column, value in enumerate(values):
                cell = QTableWidgetItem(value)
                if column == 4 and value != "Есть":
                    cell.setToolTip("Ключ не найден в Windows Credential Manager")
                self.table.setItem(row, column, cell)

    def _selected(self):
        row = self.table.currentRow()
        if row < 0 or row >= len(self._routes):
            self.show_info("Сначала выберите подключение в таблице.")
            return None
        return self._routes[row]

    def on_add(self) -> None:
        dialog = RouteDialog(self.controller, self)
        if dialog.exec() == QDialog.Accepted:
            self.refresh()
            self.controller.bus.routes_changed.emit()

    def on_edit(self) -> None:
        item = self._selected()
        if item is None:
            return
        dialog = RouteDialog(self.controller, self, route=item)
        if dialog.exec() == QDialog.Accepted:
            self.refresh()
            self.controller.bus.routes_changed.emit()

    def on_remove(self) -> None:
        item = self._selected()
        if item is None:
            return
        answer = QMessageBox.question(
            self,
            "Подтверждение",
            "Удалить подключение "
            f"{item.provider} / {item.litellm_model}?\n"
            "API-ключ будет удалён из Windows Credential Manager.",
        )
        if answer != QMessageBox.Yes:
            return
        try:
            self.controller.remove_route(item.env_name)
        except Exception as exc:
            self.show_error(str(exc))
            return
        self.status_label.setText(f"Удалено: {item.provider} / {item.litellm_model}")
        self.refresh()
        self.controller.bus.routes_changed.emit()

    def on_check(self) -> None:
        item = self._selected()
        if item is None:
            return
        api_key = self.controller.secrets.get_api_key(item.env_name)
        if not api_key:
            self.show_error(
                "В Windows Credential Manager нет ключа для этого подключения. "
                "Отредактируйте подключение и введите ключ заново."
            )
            return

        self.status_label.setText(f"Проверка {item.litellm_model}...")
        self.check_btn.setEnabled(False)

        def work() -> object:
            return validate_provider_key(item.litellm_model, api_key, item.api_base)

        def done(result) -> None:
            self.check_btn.setEnabled(True)
            ok = getattr(result, "ok", False)
            message = getattr(result, "message", str(result))
            self.status_label.setText(message)
            self.status_label.setObjectName("StatusOk" if ok else "StatusBad")
            self.status_label.style().unpolish(self.status_label)
            self.status_label.style().polish(self.status_label)

        def failed(message: str) -> None:
            self.check_btn.setEnabled(True)
            self.status_label.setText(f"Ошибка проверки: {message}")
            self.status_label.setObjectName("StatusBad")
            self.status_label.style().unpolish(self.status_label)
            self.status_label.style().polish(self.status_label)

        self.runner.submit(work, on_success=done, on_error=failed)

    def on_rebuild(self) -> None:
        try:
            self.controller.rebuild_config()
        except Exception as exc:
            self.show_error(str(exc))
            return
        self.status_label.setText("config.yaml пересобран.")
