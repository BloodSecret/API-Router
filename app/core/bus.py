from __future__ import annotations


class NullSignal:
    def connect(self, *_args, **_kwargs) -> None:
        pass

    def emit(self, *_args, **_kwargs) -> None:
        pass


class NullBus:
    """Заглушка шины для консольного режима и тестов (без Qt)."""

    def __init__(self) -> None:
        self.log_message = NullSignal()
        self.state_changed = NullSignal()
        self.routes_changed = NullSignal()
        self.settings_changed = NullSignal()

    def emit_log(self, level: str, text: str) -> None:
        pass

    def emit_state(self, state: str) -> None:
        pass

