"""Общие фикстуры: подменяем keyring на in-memory backend."""

from __future__ import annotations

import sys
import os
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


class FakeKeyring:
    """Минимальная реализация интерфейса keyring для тестов."""

    __module__ = "keyring.backends.Windows"

    priority = 10

    def __init__(self) -> None:
        self.data: dict[tuple[str, str], str] = {}

    def get_password(self, service: str, username: str):
        return self.data.get((service, username))

    def set_password(self, service: str, username: str, password: str) -> None:
        self.data[(service, username)] = password

    def delete_password(self, service: str, username: str) -> None:
        from keyring import errors as keyring_errors

        if (service, username) not in self.data:
            raise keyring_errors.PasswordDeleteError(username)
        del self.data[(service, username)]


class FakeWinVaultKeyring(FakeKeyring):
    """Имитирует WinVaultKeyring для строгой проверки backend."""

    __module__ = "keyring.backends.Windows"


# Имя класса важно: SecretStore.verify_backend() проверяет именно WinVaultKeyring.
FakeWinVaultKeyring.__name__ = "WinVaultKeyring"


@pytest.fixture()
def fake_keyring(monkeypatch):
    backend = FakeWinVaultKeyring()

    monkeypatch.setattr("keyring.get_keyring", lambda: backend)
    monkeypatch.setattr("keyring.get_password", backend.get_password)
    monkeypatch.setattr("keyring.set_password", backend.set_password)
    monkeypatch.setattr("keyring.delete_password", backend.delete_password)
    return backend


@pytest.fixture()
def controller(tmp_path, fake_keyring):
    from app.core.controller import RouterController

    return RouterController(tmp_path)


@pytest.fixture(scope="session")
def qapp():
    """Share one QApplication C++ instance across all GUI test modules."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication
    from app.ui.theme import apply_dark_theme

    app = QApplication.instance() or QApplication([])
    apply_dark_theme(app)
    return app
