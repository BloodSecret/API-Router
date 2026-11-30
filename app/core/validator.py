from __future__ import annotations

from dataclasses import dataclass

import litellm


@dataclass
class ValidationResult:
    ok: bool
    message: str


def validate_provider_key(
    litellm_model: str,
    api_key: str,
    api_base: str = "",
    timeout: int = 15,
) -> ValidationResult:
    if not api_key.strip():
        return ValidationResult(False, "API-ключ пуст.")

    kwargs: dict = {
        "model": litellm_model,
        "messages": [{"role": "user", "content": "ping"}],
        "api_key": api_key.strip(),
        "max_tokens": 5,
        "timeout": timeout,
    }
    if api_base.strip():
        kwargs["api_base"] = api_base.strip()

    try:
        litellm.completion(**kwargs)
        return ValidationResult(True, "Ключ действителен: тестовый запрос выполнен успешно.")
    except Exception as exc:
        msg = str(exc)
        if api_key.strip() in msg:
            msg = msg.replace(api_key.strip(), "[REDACTED]")
        return ValidationResult(False, f"Ошибка проверки ключа: {msg}")
