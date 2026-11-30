"""Safe presentation and coalescing for benchmark refresh progress events."""

from __future__ import annotations

import re
import time
from collections.abc import Mapping
from typing import Any

_IDENTIFIER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,39}$")
_TERMINAL_SUCCESS = {"complete", "completed", "done", "success", "finished"}
_TERMINAL_ERROR = {"error", "failed", "failure"}
_TERMINAL_STATES = _TERMINAL_SUCCESS | _TERMINAL_ERROR | {"cancelled", "canceled"}


def _field(message: Any, name: str, default: Any = None) -> Any:
    """Read a mapping/dataclass-like field without formatting its contents."""
    try:
        if isinstance(message, Mapping):
            return message.get(name, default)
        return getattr(message, name, default)
    except Exception:
        return default


def _safe_identifier(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    value = value.strip()
    if not _IDENTIFIER.fullmatch(value):
        return None
    lowered = value.lower()
    if any(marker in lowered for marker in ("secret", "token", "password", "apikey", "api_key", "authorization")):
        return None
    return value


def _nonnegative_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    try:
        number = int(value)
    except Exception:
        return None
    if isinstance(value, float) and value != number:
        return None
    if number < 0:
        return None
    return number


def _is_terminal(message: Any) -> bool:
    if _field(message, "terminal", False) is True or _field(message, "is_terminal", False) is True:
        return True
    for name in ("status", "state", "event", "kind"):
        value = _field(message, name)
        if isinstance(value, str) and value.strip().lower() in _TERMINAL_STATES:
            return True
    return False


def _terminal_text(message: Any) -> str:
    status = ""
    for name in ("status", "state", "event", "kind"):
        value = _field(message, name)
        if isinstance(value, str):
            candidate = value.strip().lower()
            if candidate in _TERMINAL_STATES:
                status = candidate
                break
    if status in _TERMINAL_SUCCESS:
        return "Обновление рейтингов завершено."
    if status in _TERMINAL_ERROR:
        return "Обновление рейтингов завершилось с ошибкой."
    if status in {"cancelled", "canceled"}:
        return "Обновление рейтингов отменено."
    if _field(message, "terminal", False) is True or _field(message, "is_terminal", False) is True:
        return "Обновление рейтингов завершено."
    return "Обновление рейтингов: прогресс недоступен."


def _grouped(number: int) -> str:
    return f"{number:,}".replace(",", " ")


def format_rating_progress(message: Any) -> str:
    """Format a RefreshProgress-like object as concise, secret-safe Russian text.

    Only allowlisted identifiers and validated counters are included. Error
    details and all unrecognized fields are intentionally never rendered.
    """
    if _is_terminal(message):
        return _terminal_text(message)

    source = _safe_identifier(_field(message, "source_id"))
    config = _safe_identifier(_field(message, "config"))
    rows = _nonnegative_int(_field(message, "rows_received"))
    total_raw = _field(message, "total_rows")
    total = None if total_raw is None else _nonnegative_int(total_raw)
    page = _nonnegative_int(_field(message, "page"))

    if source is None or rows is None or page is None or (total_raw is not None and total is None):
        return "Обновление рейтингов: прогресс недоступен."

    label = f"Рейтинги: {source}"
    if config is not None:
        label += f" / {config}"
    if total is None:
        counts = f"{_grouped(rows)} строк"
    else:
        counts = f"{_grouped(rows)} из {_grouped(total)} строк"
    return f"{label} — {counts}, страница {_grouped(page)}."


class RatingProgressGate:
    """Coalesce progress UI updates while always passing first and terminal events.

    Normal events are emitted no more often than ``interval_seconds`` and,
    when page numbers are available, only after advancing by
    ``min_page_delta`` pages. Terminal completion/error/cancellation bypasses
    both gates so the UI can promptly show its final state.
    """

    def __init__(self, interval_seconds: float = 0.5, min_page_delta: int = 1) -> None:
        interval = float(interval_seconds)
        page_delta = int(min_page_delta)
        if interval < 0:
            raise ValueError("interval_seconds must be non-negative")
        if page_delta < 1:
            raise ValueError("min_page_delta must be at least 1")
        self.interval_seconds = max(0.5, interval)
        self.min_page_delta = page_delta
        self._last_emit_at: float | None = None
        self._last_page: int | None = None
        self._last_source_key: tuple[str | None, str | None] | None = None

    def reset(self) -> None:
        """Start a fresh refresh cycle."""
        self._last_emit_at = None
        self._last_page = None
        self._last_source_key = None

    def should_emit(self, message: Any, now: float | None = None) -> bool:
        """Return whether the event should reach the UI; this never shows a toast."""
        current = time.monotonic() if now is None else float(now)
        page = _nonnegative_int(_field(message, "page"))
        source_key = (
            _safe_identifier(_field(message, "source_id")),
            _safe_identifier(_field(message, "config")),
        )
        if (self._last_emit_at is None or _is_terminal(message)
                or (source_key[0] is not None and source_key != self._last_source_key)):
            self._last_emit_at = current
            self._last_page = page
            self._last_source_key = source_key
            return True

        if current - self._last_emit_at < self.interval_seconds:
            return False
        if page is not None and self._last_page is not None:
            if page - self._last_page < self.min_page_delta:
                return False

        self._last_emit_at = current
        self._last_page = page
        self._last_source_key = source_key
        return True



