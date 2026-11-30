from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)

from app.core.models import ROUTING_STRATEGIES
from app.ui.pages.base import BasePage
from app.ui.theme import make_card


class SettingsPage(BasePage):
    title = "Settings"
    subtitle = "Порт, host, master key и параметры запуска"

    def build(self) -> None:
        header = QVBoxLayout()
        title = QLabel(self.title)
        title.setObjectName("PageTitle")
        header.addWidget(title)
        subtitle = QLabel(self.subtitle)
        subtitle.setObjectName("Hint")
        header.addWidget(subtitle)
        self._root.addLayout(header)

        card, layout = make_card("Сервер")
        form = QFormLayout()
        form.setSpacing(10)

        self.host_edit = QLineEdit("127.0.0.1")
        self.host_edit.setPlaceholderText("127.0.0.1 или 0.0.0.0")
        form.addRow("Host:", self.host_edit)

        self.port_spin = QSpinBox()
        self.port_spin.setRange(1, 65535)
        form.addRow("Порт:", self.port_spin)

        self.retries_spin = QSpinBox()
        self.retries_spin.setRange(0, 10)
        form.addRow("Повторов при ошибке:", self.retries_spin)

        layout.addLayout(form)

        self.auto_start_check = QCheckBox("Автоматически запускать LiteLLM при старте приложения")
        layout.addWidget(self.auto_start_check)

        buttons = QHBoxLayout()
        save_btn = QPushButton("Сохранить настройки")
        save_btn.setObjectName("Primary")
        save_btn.clicked.connect(self.on_save)
        buttons.addWidget(save_btn)

        reset_btn = QPushButton("Сбросить к умолчаниям")
        reset_btn.clicked.connect(self.on_reset)
        buttons.addWidget(reset_btn)
        buttons.addStretch()
        layout.addLayout(buttons)
        self._root.addWidget(card)

        key_card, key_layout = make_card("Master key")
        self.key_label = QLabel("Скрыт")
        self.key_label.setTextInteractionFlags(self.key_label.textInteractionFlags())
        key_layout.addWidget(self.key_label)

        key_buttons = QHBoxLayout()
        show_btn = QPushButton("Показать")
        show_btn.clicked.connect(self._toggle_key)
        copy_btn = QPushButton("Скопировать")
        copy_btn.clicked.connect(self._copy_key)
        regen_btn = QPushButton("Сгенерировать новый")
        regen_btn.setObjectName("Danger")
        regen_btn.clicked.connect(self._regen_key)
        key_buttons.addWidget(show_btn)
        key_buttons.addWidget(copy_btn)
        key_buttons.addWidget(regen_btn)
        key_buttons.addStretch()
        key_layout.addLayout(key_buttons)

        note = QLabel(
            "Master key хранится в Windows Credential Manager и используется LiteLLM "
            "как general_settings.master_key. В config.yaml и логах он не появляется."
        )
        note.setObjectName("Hint")
        note.setWordWrap(True)
        key_layout.addWidget(note)
        self._root.addWidget(key_card)

        backup_card, backup_layout = make_card("Резервные копии конфигурации")
        self.backup_label = QLabel("—")
        self.backup_label.setWordWrap(True)
        self.backup_label.setObjectName("Hint")
        backup_layout.addWidget(self.backup_label)

        backup_btn = QPushButton("Показать последние резервные копии")
        backup_btn.clicked.connect(self.on_show_backups)
        backup_layout.addWidget(backup_btn)
        self._root.addWidget(backup_card)

        self.status_label = QLabel("")
        self.status_label.setObjectName("Hint")
        self.status_label.setWordWrap(True)
        self._root.addWidget(self.status_label)
        self._root.addStretch()

        self._key_visible = False

    def refresh(self) -> None:
        settings = self.controller.load_settings()
        self.host_edit.setText(settings.host)
        self.port_spin.setValue(settings.port)
        self.retries_spin.setValue(settings.num_retries)
        self.auto_start_check.setChecked(settings.auto_start_server)

        try:
            backend = self.controller.secrets.verify_backend()
            self.backup_label.setText(
                f"Хранилище секретов: {backend}. "
                "Перед перезаписью config.yaml и routes.json создаётся копия в папке backups."
            )
        except Exception as exc:
            self.backup_label.setText(f"Ошибка хранилища: {exc}")

    def on_save(self) -> None:
        settings = self.controller.load_settings()
        settings.host = self.host_edit.text().strip() or "127.0.0.1"
        settings.port = self.port_spin.value()
        settings.num_retries = self.retries_spin.value()
        settings.auto_start_server = self.auto_start_check.isChecked()
        try:
            self.controller.save_settings(settings)
        except Exception as exc:
            self.show_error(str(exc))
            return
        self.status_label.setText("Настройки сохранены, config.yaml пересобран.")
        self.controller.bus.settings_changed.emit()

    def on_reset(self) -> None:
        answer = QMessageBox.question(
            self,
            "Подтверждение",
            "Сбросить host, порт, повторы и стратегию к значениям по умолчанию?",
        )
        if answer != QMessageBox.Yes:
            return
        from app.core.models import RouterSettings

        try:
            self.controller.save_settings(RouterSettings())
        except Exception as exc:
            self.show_error(str(exc))
            return
        self.refresh()
        self.status_label.setText("Настройки сброшены к умолчаниям.")

    def _toggle_key(self) -> None:
        self._key_visible = not self._key_visible
        if self._key_visible:
            try:
                self.key_label.setText(self.controller.master_key())
            except Exception as exc:
                self.key_label.setText(f"Ошибка: {exc}")
        else:
            self.key_label.setText("Скрыт")

    def _copy_key(self) -> None:
        from PySide6.QtWidgets import QApplication

        try:
            QApplication.clipboard().setText(self.controller.master_key())
            self.show_info("Master key скопирован в буфер обмена.")
        except Exception as exc:
            self.show_error(str(exc))

    def _regen_key(self) -> None:
        answer = QMessageBox.question(
            self,
            "Подтверждение",
            "Сгенерировать новый master key? Старый ключ перестанет работать.",
        )
        if answer != QMessageBox.Yes:
            return
        try:
            self.controller.regenerate_master_key()
        except Exception as exc:
            self.show_error(str(exc))
            return
        self._key_visible = False
        self.key_label.setText("Скрыт")
        self.status_label.setText("Новый master key создан в Windows Credential Manager.")

    def on_show_backups(self) -> None:
        try:
            backups = self.controller.storage.list_backups()
        except Exception as exc:
            self.show_error(str(exc))
            return
        if not backups:
            self.backup_label.setText("Резервных копий пока нет.")
            return
        names = "\n".join(path.name for path in backups[:10])
        self.backup_label.setText(
            f"Резервные копии ({len(backups)} шт., последние 10):\n{names}"
        )
