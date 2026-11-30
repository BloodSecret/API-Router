from __future__ import annotations

import secrets as py_secrets
import os
import sys
from typing import Iterable

import keyring
import keyring.errors

SERVICE_NAME = "SelfCharm-LiteLLM"
SERVICE_NAME_ENV = "SELFCHARM_KEYRING_SERVICE"
MASTER_ACCOUNT = "__LITELLM_MASTER_KEY__"


class SecretStoreError(RuntimeError):
    pass


class SecretStore:
    def __init__(self, service_name: str | None = None) -> None:
        # Переопределение имени сервиса нужно только изолированным проверкам,
        # чтобы они не трогали рабочие ключи в Windows Credential Manager.
        self.service_name = service_name or os.environ.get(SERVICE_NAME_ENV) or SERVICE_NAME

    def verify_backend(self) -> str:
        try:
            backend = keyring.get_keyring()
            name = backend.__class__.__name__
            module = backend.__class__.__module__ or ""
            is_windows_vault = (
                name == "WinVaultKeyring"
                and (module.endswith(".Windows") or ".Windows." in module)
            )
            if sys.platform == "win32" and not is_windows_vault:
                raise SecretStoreError(
                    f"Активный backend keyring «{name}» не является "
                    "Windows Credential Manager (WinVaultKeyring)."
                )
            if getattr(backend, "priority", 0) <= 0:
                raise SecretStoreError(
                    "Не найден безопасный backend keyring для хранения секретов."
                )
            return backend.__class__.__name__
        except SecretStoreError:
            raise
        except Exception as exc:
            raise SecretStoreError(
                f"Ошибка инициализации Windows Credential Manager: {exc}"
            ) from exc

    def get_api_key(self, env_name: str) -> str | None:
        if not env_name:
            return None
        return keyring.get_password(self.service_name, env_name)

    def set_api_key(self, env_name: str, api_key: str) -> None:
        if not env_name or not api_key.strip():
            raise SecretStoreError("Имя переменной и API-ключ не могут быть пустыми.")
        try:
            keyring.set_password(self.service_name, env_name, api_key.strip())
        except Exception as exc:
            raise SecretStoreError(
                f"Не удалось сохранить ключ в Windows Credential Manager: {exc}"
            ) from exc

    def delete_api_key(self, env_name: str) -> None:
        if not env_name:
            return
        try:
            keyring.delete_password(self.service_name, env_name)
        except keyring.errors.PasswordDeleteError:
            pass
        except Exception as exc:
            raise SecretStoreError(
                f"Не удалось удалить ключ из Windows Credential Manager: {exc}"
            ) from exc

    def get_master_key(self) -> str | None:
        return keyring.get_password(self.service_name, MASTER_ACCOUNT)

    def ensure_master_key(self) -> str:
        value = self.get_master_key()
        if not value:
            value = "sk-" + py_secrets.token_urlsafe(40)
            self.set_api_key(MASTER_ACCOUNT, value)
        return value

    def regenerate_master_key(self) -> str:
        value = "sk-" + py_secrets.token_urlsafe(40)
        self.set_api_key(MASTER_ACCOUNT, value)
        return value

    def collect_all_secrets(self, env_names: Iterable[str]) -> list[str]:
        values: list[str] = []
        master = self.get_master_key()
        if master:
            values.append(master)
        for name in env_names:
            val = self.get_api_key(name)
            if val:
                values.append(val)
        return values


def mask_secret(value: str | None) -> str:
    if not value:
        return "Отсутствует"
    if len(value) <= 8:
        return "••••••••"
    return f"{value[:4]}••••{value[-4:]}"


def redact_secrets(text: str, secret_values: Iterable[str]) -> str:
    result = text
    for secret in secret_values:
        if secret and len(secret) >= 6 and secret in result:
            result = result.replace(secret, "[REDACTED]")
    return result
