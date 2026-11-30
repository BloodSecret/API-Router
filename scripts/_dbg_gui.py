import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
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
win.show()

pages = [win.pages[i].title for i in range(win.stack.count())]
print("pages:", pages)

# переключение по всем вкладкам
for row in range(win.nav.count()):
    win.nav.setCurrentRow(row)
    app.processEvents()
    print(f"tab {row} ok: {win.stack.currentWidget().title}")

win.nav.setCurrentRow(0)
app.processEvents()
print("api:", win.pages[0].api_label.text())
print("routes:", win.pages[0].routes_count_label.text())
print("state:", win.pages[0].status_label.text())

win.close()
app.processEvents()
print("GUI SMOKE OK")

