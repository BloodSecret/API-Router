from __future__ import annotations

from PySide6.QtWidgets import QVBoxLayout, QWidget


class BasePage(QWidget):
    """Базовая страница с заголовком и рабочей областью."""

    title = ""
    subtitle = ""

    def __init__(self, controller, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.controller = controller
        self._root = QVBoxLayout(self)
        self._root.setContentsMargins(24, 20, 24, 20)
        self._root.setSpacing(16)

    def build(self) -> None:
        """Создать содержимое страницы. Вызывается один раз."""

    def refresh(self) -> None:
        """Обновить данные страницы. Вызывается при переключении вкладки."""

    def show_error(self, message: str) -> None:
        from PySide6.QtWidgets import QMessageBox

        QMessageBox.critical(self, "Ошибка", message)

    def show_info(self, message: str) -> None:
        from PySide6.QtWidgets import QMessageBox

        QMessageBox.information(self, "Информация", message)
