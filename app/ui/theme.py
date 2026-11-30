from __future__ import annotations

from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication, QFrame, QLabel, QVBoxLayout, QWidget

COLORS = {
    "bg": "#0e1116",
    "bg_alt": "#141922",
    "panel": "#171d27",
    "panel_alt": "#1d2430",
    "border": "#252d3a",
    "text": "#e6ebf2",
    "text_dim": "#94a3b8",
    "accent": "#4f8cff",
    "accent_hover": "#3d7bf0",
    "success": "#3fb950",
    "warning": "#d29922",
    "danger": "#f85149",
}

_STYLE = """
        QWidget {
            background-color: %(bg)s;
            color: %(text)s;
        }
        QLabel {
            background: transparent;
        }
        QFrame#Sidebar {
            background-color: %(bg_alt)s;
            border-right: 1px solid %(border)s;
        }
        QFrame#Card {
            background-color: %(panel)s;
            border: 1px solid %(border)s;
            border-radius: 10px;
        }
        QLabel#PageTitle {
            font-size: 20px;
            font-weight: 600;
        }
        QLabel#CardTitle {
            font-size: 13px;
            font-weight: 600;
            color: %(text_dim)s;
        }
        QLabel#StatusOk { color: %(success)s; font-weight: 600; }
        QLabel#StatusBad { color: %(danger)s; font-weight: 600; }
        QLabel#StatusWarn { color: %(warning)s; font-weight: 600; }
        QLabel#Hint { color: %(text_dim)s; }
        QPushButton {
            background-color: %(panel_alt)s;
            border: 1px solid %(border)s;
            border-radius: 6px;
            padding: 7px 14px;
            color: %(text)s;
        }
        QPushButton:hover { background-color: %(border)s; }
        QPushButton:disabled { color: %(text_dim)s; background-color: %(bg_alt)s; }
        QPushButton#Primary {
            background-color: %(accent)s;
            border: 1px solid %(accent)s;
            color: #ffffff;
            font-weight: 600;
        }
        QPushButton#Primary:hover { background-color: %(accent_hover)s; }
        QPushButton#Danger { color: %(danger)s; }
        QPushButton#Danger:hover { background-color: rgba(248, 81, 73, 0.15); }
        QPushButton#Success { color: %(success)s; }
        QPushButton#Success:hover { background-color: rgba(63, 185, 80, 0.15); }
        QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QComboBox {
            background-color: %(bg_alt)s;
            border: 1px solid %(border)s;
            border-radius: 6px;
            padding: 6px 8px;
            selection-background-color: %(accent)s;
        }
        QLineEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QComboBox:focus {
            border: 1px solid %(accent)s;
        }
        QComboBox::drop-down { border: none; width: 20px; }
        QComboBox QAbstractItemView {
            background-color: %(panel)s;
            border: 1px solid %(border)s;
            selection-background-color: %(accent)s;
        }
        QTableWidget, QTreeWidget, QListWidget {
            background-color: %(panel)s;
            border: 1px solid %(border)s;
            border-radius: 8px;
            gridline-color: %(border)s;
        }
        QHeaderView::section {
            background-color: %(panel_alt)s;
            color: %(text_dim)s;
            border: none;
            border-bottom: 1px solid %(border)s;
            padding: 6px;
            font-weight: 600;
        }
        QTableWidget::item:selected { background-color: %(accent)s; color: #ffffff; }
        QTabWidget::pane {
            border: 1px solid %(border)s;
            border-radius: 8px;
            top: -1px;
        }
        QTabBar::tab {
            background: transparent;
            color: %(text_dim)s;
            padding: 7px 14px;
            border-bottom: 2px solid transparent;
        }
        QTabBar::tab:selected { color: %(text)s; border-bottom: 2px solid %(accent)s; }
        QScrollBar:vertical { background: transparent; width: 10px; margin: 0; }
        QScrollBar::handle:vertical { background: %(border)s; border-radius: 5px; min-height: 24px; }
        QScrollBar::add-line, QScrollBar::sub-line { height: 0; width: 0; }
        QScrollBar:horizontal { background: transparent; height: 10px; }
        QScrollBar::handle:horizontal { background: %(border)s; border-radius: 5px; min-width: 24px; }
        QStatusBar { background-color: %(bg_alt)s; color: %(text_dim)s; }
        QToolTip {
            background-color: %(panel_alt)s;
            color: %(text)s;
            border: 1px solid %(border)s;
        }
        """


def apply_dark_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    palette = QPalette()
    palette.setColor(QPalette.Window, QColor(COLORS["bg"]))
    palette.setColor(QPalette.WindowText, QColor(COLORS["text"]))
    palette.setColor(QPalette.Base, QColor(COLORS["bg_alt"]))
    palette.setColor(QPalette.AlternateBase, QColor(COLORS["panel"]))
    palette.setColor(QPalette.Text, QColor(COLORS["text"]))
    palette.setColor(QPalette.Button, QColor(COLORS["panel_alt"]))
    palette.setColor(QPalette.ButtonText, QColor(COLORS["text"]))
    palette.setColor(QPalette.Highlight, QColor(COLORS["accent"]))
    palette.setColor(QPalette.HighlightedText, QColor("#ffffff"))
    palette.setColor(QPalette.ToolTipBase, QColor(COLORS["panel_alt"]))
    palette.setColor(QPalette.ToolTipText, QColor(COLORS["text"]))
    palette.setColor(QPalette.Disabled, QPalette.Text, QColor(COLORS["text_dim"]))
    palette.setColor(QPalette.Disabled, QPalette.ButtonText, QColor(COLORS["text_dim"]))
    app.setPalette(palette)
    app.setFont(QFont("Segoe UI", 10))
    app.setStyleSheet(_STYLE % COLORS)


def make_card(title: str = "") -> tuple[QWidget, QVBoxLayout]:
    card = QFrame()
    card.setObjectName("Card")
    layout = QVBoxLayout(card)
    layout.setContentsMargins(16, 14, 16, 16)
    layout.setSpacing(10)
    if title:
        label = QLabel(title)
        label.setObjectName("CardTitle")
        layout.addWidget(label)
    return card, layout
