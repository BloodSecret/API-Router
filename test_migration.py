from __future__ import annotations

import os
from pathlib import Path

from app.main import resolve_root_dir
from app.core.paths import prepare_data_dir


def test_frozen_root_uses_local_appdata(monkeypatch, tmp_path):
    monkeypatch.setattr("sys.frozen", True, raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert resolve_root_dir() == tmp_path / "APIRouter"


def test_migration_never_overwrites_or_deletes_legacy_data(monkeypatch, tmp_path):
    old = tmp_path / "old"
    old.mkdir()
    (old / "routes.json").write_text('[{"provider":"kept"}]', encoding="utf-8")
    (old / "settings.json").write_text('{"port":4444}', encoding="utf-8")
    target = tmp_path / "new"
    target.mkdir()
    (target / "settings.json").write_text('{"port":4000}', encoding="utf-8")
    monkeypatch.setattr("app.core.paths.legacy_data_dirs", lambda: (old,))
    assert prepare_data_dir(target) == ["routes.json"]
    assert (target / "settings.json").read_text() == '{"port":4000}'
    assert (old / "routes.json").exists()
    assert (target / "database").is_dir()
