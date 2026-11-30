"""Small, testable native window helpers without importing Qt WebEngine."""

from __future__ import annotations

import sys
from pathlib import Path


TITLEBAR_HEIGHT = 40
WINDOW_CONTROL_WIDTH = 150


def app_icon_path() -> Path:
    """Resolve the designer-provided .ico in source and PyInstaller layouts."""
    if getattr(sys, "frozen", False):
        root = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent)) / "assets"
    else:
        root = Path(__file__).resolve().parents[2] / "иконка"
    return root / "API Router.ico"


def is_titlebar_drag_point(x: float, y: float, width: float) -> bool:
    """Only the empty part of the 40 px titlebar starts a window move."""
    return 0 <= y < TITLEBAR_HEIGHT and 0 <= x < max(0, width - WINDOW_CONTROL_WIDTH)


def is_titlebar_toggle_point(x: float, y: float, width: float) -> bool:
    """Double-clicks in the draggable titlebar area toggle maximize state."""
    return is_titlebar_drag_point(x, y, width)


def _start_win32_window_move(window) -> bool:
    """Fallback for QWebEngine event delivery on Windows frameless windows."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.ReleaseCapture()
        user32.SendMessageW(wintypes.HWND(int(window.winId())), 0x00A1, 0x0002, 0)
        return True
    except (AttributeError, OSError, TypeError, ValueError):
        return False


def begin_window_move(window) -> bool:
    """Use Qt's native move where available, then the Windows caption fallback."""
    handle = window.windowHandle()
    if handle is not None:
        try:
            if handle.startSystemMove():
                return True
        except RuntimeError:
            pass
    return _start_win32_window_move(window)
