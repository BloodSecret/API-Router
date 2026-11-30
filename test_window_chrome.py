from __future__ import annotations

import struct
from pathlib import Path


def test_drag_hit_region_is_titlebar_only_and_excludes_controls():
    from app.ui.window_chrome import is_titlebar_drag_point

    assert is_titlebar_drag_point(300, 20, 1280)
    assert not is_titlebar_drag_point(300, 45, 1280)
    assert not is_titlebar_drag_point(1270, 20, 1280)
    assert not is_titlebar_drag_point(-1, 20, 1280)


def test_titlebar_double_click_toggles_only_in_drag_area():
    from app.ui.window_chrome import is_titlebar_toggle_point

    assert is_titlebar_toggle_point(300, 20, 1280)
    assert not is_titlebar_toggle_point(1270, 20, 1280)
    assert not is_titlebar_toggle_point(300, 45, 1280)


def test_webview_handles_titlebar_double_click_natively():
    from pathlib import Path

    source = (Path(__file__).resolve().parents[1] / "app" / "ui" / "web_window.py").read_text(encoding="utf-8")
    assert "def mouseDoubleClickEvent" in source
    assert "def mouseMoveEvent" in source
    assert "self.window.move(self._drag_window_origin + delta)" in source
    assert "is_titlebar_toggle_point" in source


def test_qt_system_move_falls_back_to_windows_non_client_move(monkeypatch):
    from app.ui import window_chrome

    class Handle:
        def startSystemMove(self):
            return False

    class Window:
        def windowHandle(self):
            return Handle()

    calls = []
    monkeypatch.setattr(window_chrome, "_start_win32_window_move", lambda window: calls.append(window) or True)

    window = Window()
    assert window_chrome.begin_window_move(window) is True
    assert calls == [window]


def test_app_icon_resolves_in_source_and_pyinstaller_layout(tmp_path, monkeypatch):
    import sys
    from app.ui.window_chrome import app_icon_path

    source = Path(__file__).resolve().parents[1] / "иконка" / "API Router.ico"
    assert app_icon_path() == source
    assert source.is_file()
    header = source.read_bytes()[:6]
    reserved, icon_type, image_count = struct.unpack("<HHH", header)
    assert reserved == 0 and icon_type == 1 and image_count > 0

    packaged = tmp_path / "assets" / "API Router.ico"
    packaged.parent.mkdir()
    packaged.write_bytes(b"test-icon")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    assert app_icon_path() == packaged


def test_both_pyinstaller_specs_embed_the_icon():
    root = Path(__file__).resolve().parents[1]
    for spec in (root / "router_onefile.spec", root / "router.spec"):
        text = spec.read_text(encoding="utf-8")
        assert 'icon=str(APP_ICON)' in text
        assert 'datas += [(str(APP_ICON), "assets")]' in text
        assert 'collect_submodules("llama_cpp")' in text
        assert 'collect_submodules("telethon")' not in text
        assert 'collect_dynamic_libs("llama_cpp")' in text
from pathlib import Path


def test_desktop_layout_keeps_sidebar_pinned_and_scrolls_only_content():
    root = Path(__file__).resolve().parents[1]
    css = (root / "app" / "web" / "style.css").read_text(encoding="utf-8")
    assert ".app-shell{height:100vh" in css
    assert ".sidebar{width:224px;flex:none" in css and "justify-content:flex-start" in css
    assert ".side-status{margin-top:auto" in css
    assert ".content{flex:1;min-width:0" in css and "overflow-y:auto" in css


def test_titlebar_drag_is_handled_by_native_webview_without_competing_js_capture():
    root = Path(__file__).resolve().parents[1]
    js = (root / "app" / "web" / "app.js").read_text(encoding="utf-8")
    bridge = (root / "app" / "ui" / "web_bridge.py").read_text(encoding="utf-8")
    window = (root / "app" / "ui" / "web_window.py").read_text(encoding="utf-8")
    assert "def mouseMoveEvent" in window
    assert "def mouseDoubleClickEvent" in window
    assert "beginWindowMove" not in js
    assert "def beginWindowMove" in bridge


def test_desktop_shortcut_uses_supplied_icon_file():
    root = Path(__file__).resolve().parents[1]
    script = (root / "scripts" / "install_desktop_shortcut.ps1").read_text(encoding="utf-8")
    assert "API Router.ico" in script
    assert "IconLocation" in script
