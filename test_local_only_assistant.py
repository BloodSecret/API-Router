from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_assistant_ui_does_not_offer_third_party_account_login():
    source = (ROOT / "app" / "web" / "app.js").read_text(encoding="utf-8")
    for capability in ("telegram_connect", "telegram_scan_start", "name='api_hash'",
                       'name="api_hash"', "telegram_settings", "session_string"):
        assert capability not in source


def test_dependencies_do_not_install_a_telegram_user_account_client():
    requirements = (ROOT / "requirements.txt").read_text(encoding="utf-8").casefold()
    assert "telethon" not in requirements


def test_stage_one_explicitly_states_that_posted_keys_are_not_saved():
    source = (ROOT / "app" / "web" / "app.js").read_text(encoding="utf-8")
    assert "НЕ сохраняются" in source
    assert "keys_saved" in source
