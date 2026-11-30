from __future__ import annotations

from PySide6.QtCore import QObject, Signal

from app.core.bus import NullBus

class AppBus(QObject):
    """Шина сигналов между фоновыми потоками и GUI."""

    log_message = Signal(str, str)   # level, text
    state_changed = Signal(str)      # состояние сервера
    routes_changed = Signal()
    settings_changed = Signal()

    def emit_log(self, level: str, text: str) -> None:
        self.log_message.emit(level, text)

    def emit_state(self, state: str) -> None:
        self.state_changed.emit(state)
