"""Проверка keyring в собранном GUI-exe (--check-keyring режим)."""

import sys
from pathlib import Path

sys.path.insert(0, r"C:\AI-Router")

from app.core.secrets import SecretStore

store = SecretStore()
try:
    print("backend:", store.verify_backend())
    store.set_api_key("__TEST_KEY__", "sk-test-123")
    print("get:", store.get_api_key("__TEST_KEY__"))
    store.delete_api_key("__TEST_KEY__")
    print("OK")
except Exception as exc:
    print("FAIL:", type(exc).__name__, exc)

