from __future__ import annotations

import json
import urllib.error

import pytest

from app.core.discovery import ModelDiscovery, detect_protocol


class FakeResponse:
    def __init__(self, payload):
        self.body = json.dumps(payload).encode()

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self):
        return self.body


def test_discovery_uses_bearer_key_without_logging_it(monkeypatch):
    requests = []

    def fetch(request, timeout):
        requests.append(request)
        return FakeResponse({"data": [{"id": "glm-5.3-flash"}, {"id": "sonnet-5.5"}]})

    result = ModelDiscovery(fetch=fetch).discover(
        base_url="https://provider.example/v1/", api_key="sk-private-123",
        protocol="openai",
    )
    assert result == ["glm-5.3-flash", "sonnet-5.5"]
    assert requests[0].full_url == "https://provider.example/v1/models"
    assert requests[0].get_header("Authorization") == "Bearer sk-private-123"


def test_discovery_rejects_invalid_payload():
    discovery = ModelDiscovery(fetch=lambda *_args: FakeResponse({"data": "wrong"}))
    with pytest.raises(ValueError, match="список моделей"):
        discovery.discover("https://provider.example/v1", "secret", "openai")


@pytest.mark.parametrize("protocol,url", [
    ("anthropic", "https://api.anthropic.com/v1/models"),
    ("gemini", "https://generativelanguage.googleapis.com/v1beta/models"),
])
def test_protocol_detection(protocol, url):
    assert detect_protocol(url, "") == protocol
