import os
import sys
from pathlib import Path

os.environ.pop("QT_QPA_PLATFORM", None)
sys.path.insert(0, r"C:\AI-Router")
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from app.core.controller import RouterController
from app.ui.bus import AppBus
from app.ui.main_window import MainWindow
from app.ui.theme import apply_dark_theme

app = QApplication([])
apply_dark_theme(app)
bus = AppBus()


def forward(level, text):
    if level == "STATE":
        bus.state_changed.emit(text)
    else:
        bus.log_message.emit(level, text)


root = Path(r"C:\AI-Router")
ctrl = RouterController(root, log_callback=forward)
ctrl.bus = bus
win = MainWindow(ctrl)
win.resize(1280, 820)
win.show()


def shot():
    win.grab().save(r"C:\AI-Router\screenshots\dashboard.png")
    win.nav.setCurrentRow(1)
    app.processEvents()
    QTimer.singleShot(600, shot2)


def shot2():
    win.grab().save(r"C:\AI-Router\screenshots\providers.png")
    win.nav.setCurrentRow(3)
    app.processEvents()
    QTimer.singleShot(600, shot3)


def shot3():
    win.grab().save(r"C:\AI-Router\screenshots\routing.png")
    win.nav.setCurrentRow(4)
    app.processEvents()
    QTimer.singleShot(600, shot4)


def shot4():
    win.grab().save(r"C:\AI-Router\screenshots\logs.png")
    win.nav.setCurrentRow(5)
    app.processEvents()
    QTimer.singleShot(600, finish)


def finish():
    win.grab().save(r"C:\AI-Router\screenshots\settings.png")
    win.close()
    app.quit()


QTimer.singleShot(1500, shot)
app.exec()
print("SHOTS DONE")

