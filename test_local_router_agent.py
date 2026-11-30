from __future__ import annotations

import json

import pytest

from app.core.agent.router_agent import AgentError, RouterAgent


def tool_call(name, args, call_id="local-call"):
    return {"choices": [{"message": {"tool_calls": [{
        "id": call_id, "type": "function",
        "function": {"name": name, "arguments": json.dumps(args)},
    }]}}]}


def final(text="Готово"):
    return {"choices": [{"message": {"content": text}}]}


def test_local_backend_does_not_resolve_provider_or_start_proxy(controller):
    calls = []
    def local_complete(payload):
        calls.append(payload)
        return final("Локально готово")
    agent = RouterAgent(controller, local_completion=local_complete,
                        ensure_proxy=lambda: pytest.fail("local mode must not start LiteLLM"))

    result = agent.run("Проверь базовое состояние", model="local-qwen")

    assert result.text == "Локально готово"
    assert len(calls) == 1
    assert calls[0]["model"] == "qwen3.5-9b-local"
    assert calls[0]["tools"]
    assert "create_credential_from_candidate" in {
        tool["function"]["name"] for tool in calls[0]["tools"]
    }


def test_local_secret_candidate_is_saved_only_to_keyring_not_model_or_tool_result(controller, monkeypatch):
    registry = controller.get_registry()
    provider = controller.create_provider({
        "id": "local-gemini", "name": "Gemini", "adapter": "gemini",
        "base_url": "https://generativelanguage.googleapis.com/v1beta", "protocol": "gemini",
    })
    secret = "AIzaSyLOCAL-FAKE-CANDIDATE-0123456789"
    controller.discover_models = lambda credential_id, **kwargs: {credential_id: ["gemini-test"]}
    replies = [
        tool_call("create_credential_from_candidate", {
            "provider_id": provider["id"], "name": "Telegram key", "candidate_id": "secret_1",
        }),
        final("Gemini подключён, модели обнаружены."),
    ]
    requests = []
    def local_complete(payload):
        requests.append(payload)
        return replies.pop(0)
    agent = RouterAgent(controller, local_completion=local_complete,
                        local_secret_candidates={"secret_1": secret})

    result = agent.run("Добавь Gemini. API key скрыт как [СЕКРЕТ secret_1]", model="local-qwen")

    credential = registry.list_credentials(provider["id"])[0]
    assert controller.secrets.get_api_key(credential["keyring_ref"]) == secret
    assert secret not in repr(requests)
    assert secret not in repr(result)
    assert "create_credential_from_candidate" in {t["function"]["name"] for t in requests[0]["tools"]}
    assert result.tool_calls == 1


def test_local_credential_tool_rejects_unknown_secret_candidate_without_creating_key(controller):
    provider = controller.create_provider({
        "id": "p", "name": "Gemini", "adapter": "gemini",
        "base_url": "https://generativelanguage.googleapis.com/v1beta", "protocol": "gemini",
    })
    agent = RouterAgent(controller, local_completion=lambda _p: {}, local_secret_candidates={})

    with pytest.raises(AgentError):
        agent._execute_tool("create_credential_from_candidate", {
            "provider_id": provider["id"], "name": "Key", "candidate_id": "secret_999",
        }, "Добавь Gemini")

    assert controller.get_registry().list_credentials() == []


def test_candidate_credential_result_reports_safe_model_discovery_http_status(controller, monkeypatch):
    provider = controller.create_provider({
        "id": "discovery-error", "name": "Discovery Error", "adapter": "openai",
        "base_url": "https://discovery-error.example/v1", "protocol": "openai",
    })
    secret = "sk-secret-candidate-123456789"
    monkeypatch.setattr(controller, "discover_models", lambda credential_id, **_kwargs: {
        credential_id: {"error": "API списка моделей вернул HTTP 403."},
    })
    agent = RouterAgent(controller, local_completion=lambda _p: {},
                        local_secret_candidates={"secret_1": secret})

    result = agent._execute_tool("create_credential_from_candidate", {
        "provider_id": provider["id"], "name": "test", "candidate_id": "secret_1",
    }, "Добавь credential с API key")

    assert result["discovery_needs_manual_check"] is True
    assert result["discovery_http_status"] == 403
    assert secret not in repr(result)


def test_local_provider_preset_allows_verified_gemini_url_but_not_unknown_url(controller):
    agent = RouterAgent(controller, local_completion=lambda _p: {})
    good = {
        "provider_id": "preset-gemini", "name": "Google Gemini", "adapter": "gemini",
        "base_url": "https://generativelanguage.googleapis.com/v1beta", "protocol": "gemini",
    }

    result = agent._execute_tool("create_provider", good, "Добавь Google Gemini")

    assert result["provider"]["adapter"] == "gemini"
    assert controller.get_registry().get_provider("preset-gemini")["base_url"].endswith("/v1beta")
    bad = {**good, "provider_id": "bad", "base_url": "https://unlisted.invalid/v1"}
    with pytest.raises(AgentError):
        agent._execute_tool("create_provider", bad, "Добавь Google Gemini")


def test_list_models_labels_logical_ids_separately_from_provider_model_ids(controller):
    provider = controller.create_provider({
        "id": "model-id-contract", "name": "Contract Test", "adapter": "openai",
        "base_url": "https://contract.example/v1", "protocol": "openai",
    })
    credential = controller.create_credential({
        "provider_id": provider["id"], "name": "test", "api_key": "sk-contract-test",
    })
    controller.get_registry().discover_models(credential["id"], ["real/vendor-model-7"])
    agent = RouterAgent(controller, local_completion=lambda _p: {})

    result = agent._execute_tool("list_models", {}, "Покажи список моделей")
    model = result["models"][0]

    assert model["logical_model_id"] == controller.get_registry().list_models()[0]["id"]
    assert model["real_model_ids"] == ["real/vendor-model-7"]
    assert model["sources"][0]["real_model_id"] == "real/vendor-model-7"
    assert "id" not in model


@pytest.mark.parametrize("prompt", [
    "запроси список моделей через GET",
    "получи каталог доступных моделей",
    "запросить каталог моделей для credential",
])
def test_explicit_model_discovery_understands_catalog_and_list_requests(prompt):
    assert RouterAgent._explicit_discovery(prompt)


def test_local_agent_auto_merges_only_exact_real_model_ids(controller):
    registry = controller.get_registry()
    models = []
    for provider_id, discovered_id in (("provider-a", "legacy-id-a"), ("provider-b", "legacy-id-b")):
        provider = controller.create_provider({
            "id": provider_id, "name": provider_id, "adapter": "openai",
            "base_url": f"https://{provider_id}.example/v1", "protocol": "openai",
        })
        credential = controller.create_credential({
            "provider_id": provider["id"], "name": "key", "api_key": "sk-test-" + provider_id,
        })
        registry.discover_models(credential["id"], [discovered_id])
        model = next(item for item in registry.list_models() if any(
            source["credential_id"] == credential["id"] for source in item["sources"]
        ))
        registry.set_source_model_id(model["sources"][0]["id"], "vendor/shared-sonnet-5.5")
        models.append(registry.get_model(model["id"]))
    agent = RouterAgent(controller, local_completion=lambda _p: {})

    result = agent._execute_tool("match_models", {
        "target_model_id": models[0]["id"], "source_model_id": models[1]["id"],
    }, "Добавь модели из двух источников")

    assert len(result["sources"]) == 2
    assert len(registry.list_models()) == 1


def test_local_agent_does_not_auto_merge_different_version_ids(controller):
    registry = controller.get_registry()
    models = []
    for provider_id, model_id in (("provider-a", "sonnet-5.4"), ("provider-b", "sonnet-5.5")):
        provider = controller.create_provider({
            "id": provider_id, "name": provider_id, "adapter": "openai",
            "base_url": f"https://{provider_id}.example/v1", "protocol": "openai",
        })
        credential = controller.create_credential({
            "provider_id": provider["id"], "name": "key", "api_key": "sk-test-" + provider_id,
        })
        registry.discover_models(credential["id"], [model_id])
        models.append(next(item for item in registry.list_models() if any(
            source["credential_id"] == credential["id"] for source in item["sources"]
        )))
    agent = RouterAgent(controller, local_completion=lambda _p: {})

    with pytest.raises(AgentError, match="!|ручн"):
        agent._execute_tool("match_models", {
            "target_model_id": models[0]["id"], "source_model_id": models[1]["id"],
        }, "Добавь модели из двух источников")


def test_local_agent_respects_manual_split_override_for_exact_ids(controller):
    registry = controller.get_registry()
    providers = []
    for provider_id in ("provider-a", "provider-b"):
        provider = controller.create_provider({
            "id": provider_id, "name": provider_id, "adapter": "openai",
            "base_url": f"https://{provider_id}.example/v1", "protocol": "openai",
        })
        credential = controller.create_credential({
            "provider_id": provider["id"], "name": "key", "api_key": "sk-test-" + provider_id,
        })
        registry.discover_models(credential["id"], ["same-exact-id"])
        providers.append(credential)
    merged = registry.list_models()[0]
    separated = registry.split_source(next(s["id"] for s in merged["sources"]
                                           if s["credential_id"] == providers[1]["id"]))
    first, second = registry.list_models()
    agent = RouterAgent(controller, local_completion=lambda _p: {})

    with pytest.raises(AgentError, match="!|ручн"):
        agent._execute_tool("match_models", {
            "target_model_id": first["id"], "source_model_id": second["id"],
        }, "Добавь модели из двух источников")

    assert len(registry.list_models()) == 2
    assert registry.get_model(separated["id"])["sources"][0]["model_id"] == "same-exact-id"
