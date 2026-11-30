from __future__ import annotations

from app.core.models import RouteItem, RouterSettings, infer_model_capability


def test_capability_detection():
    assert infer_model_capability("openai/gpt-4o") == "chat"
    assert infer_model_capability("openai/text-embedding-3-small") == "embedding"
    assert infer_model_capability("openai/dall-e-3") == "image_generation"
    assert infer_model_capability("openai/whisper-1") == "audio_transcription"


def test_route_item_defaults():
    item = RouteItem(provider="OpenAI", litellm_model="openai/gpt-4o", env_name="ROUTE_KEY_0001")
    assert item.model_alias == "unified"
    assert item.enabled is True
    assert item.capability == "chat"


def test_route_item_roundtrip():
    item = RouteItem(
        provider="OpenAI",
        litellm_model="openai/gpt-4o",
        env_name="ROUTE_KEY_0001",
        api_base="https://x/v1",
        model_alias="chat",
        enabled=False,
    )
    restored = RouteItem.from_dict(item.to_dict())
    assert restored.to_dict() == item.to_dict()


def test_settings_sanitizes_invalid_values():
    settings = RouterSettings.from_dict(
        {"host": "", "port": "не число", "num_retries": 999, "routing_strategy": "нет"}
    )
    assert settings.port == 4000
    assert settings.num_retries == 10
    assert settings.routing_strategy == "simple-shuffle"
    assert settings.host == "127.0.0.1"


def test_smart_routing_settings_defaults_and_limits():
    settings = RouterSettings.from_dict({"max_concurrent_requests": 1000, "request_timeout_seconds": 1})
    assert RouterSettings().max_concurrent_requests == 5
    assert RouterSettings().request_timeout_seconds == 600
    assert RouterSettings().discovery_interval_hours == 24
    assert settings.max_concurrent_requests == 100
    assert settings.request_timeout_seconds == 5
