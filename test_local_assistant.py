from __future__ import annotations

import hashlib
import threading
from pathlib import Path

import pytest

from app.core.assistant.local_model import ModelArtifact, ModelIntegrityError, LocalModelManager, LocalModelRuntime
from app.core.assistant.post_parser import parse_model_response
from app.core.assistant.import_service import LocalImportService
from app.core.assistant.service import LocalAdminAssistant


class FakeResponse:
    def __init__(self, body: bytes):
        self.body = body
        self.position = 0

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, size=-1):
        if size < 0:
            size = len(self.body) - self.position
        part = self.body[self.position:self.position + size]
        self.position += len(part)
        return part


def artifact_for(payload: bytes) -> ModelArtifact:
    return ModelArtifact(
        filename="small.gguf", url="https://models.example/small.gguf",
        size=len(payload), sha256=hashlib.sha256(payload).hexdigest(),
        repository="test/model", revision="pinned-revision", license="test",
    )


def test_local_model_download_is_verified_cached_and_atomic(tmp_path: Path):
    payload = b"a local quantized model fixture"
    calls = []
    progress = []

    def opener(_request, timeout=60):
        assert timeout == 60
        calls.append(True)
        return FakeResponse(payload)

    manager = LocalModelManager(tmp_path, artifact=artifact_for(payload), opener=opener, chunk_size=7)
    path = manager.ensure_model(progress=lambda received, total: progress.append((received, total)))

    assert path.read_bytes() == payload
    assert calls == [True]
    assert progress[-1] == (len(payload), len(payload))
    assert not path.with_suffix(path.suffix + ".part").exists()
    assert manager.ensure_model() == path
    assert calls == [True]


def test_local_model_download_rejects_bad_hash_and_removes_partial_file(tmp_path: Path):
    artifact = artifact_for(b"expected model")
    manager = LocalModelManager(
        tmp_path, artifact=artifact, opener=lambda _request, **_kwargs: FakeResponse(b"bad model 1234"), chunk_size=4,
    )

    with pytest.raises(ModelIntegrityError, match="SHA-256"):
        manager.ensure_model()

    assert not manager.model_path.exists()
    assert not manager.model_path.with_suffix(manager.model_path.suffix + ".part").exists()


def test_parser_keeps_only_source_evidenced_secrets_and_collects_all_links():
    source = (
        "Provider: ExampleAI\nAdapter: openai\nBase URL: https://api.example.test/v1\n"
        "Model: qwen-coder-32b\nKey: sk-live-example-0123456789\n"
        "Register: https://example.test/signup\nDocs: https://docs.example.test/key"
    )
    model_response = '''{"providers":[{"name":"ExampleAI","adapter":"openai","protocol":"openai",
      "base_url":"https://api.example.test/v1","api_keys":["sk-live-example-0123456789","sk-invented-secret-9876543210"],
      "models":["qwen-coder-32b","fictional-model"],"registration_links":["https://example.test/signup","https://invented.example"]}] }'''

    result = parse_model_response(model_response, source)
    public = result.to_public()

    assert len(result.providers) == 1
    candidate = result.providers[0]
    assert candidate.name == "ExampleAI"
    assert candidate.api_keys == ["sk-live-example-0123456789"]
    assert candidate.models == ["qwen-coder-32b"]
    assert result.links == ["https://api.example.test/v1", "https://example.test/signup", "https://docs.example.test/key"]
    assert "sk-live-example-0123456789" not in repr(public)
    assert candidate.api_key_masks == ["sk-l••••6789"]
    assert "invented.example" not in result.links


def test_parser_handles_invalid_or_empty_model_response_without_inventing_candidates():
    result = parse_model_response("not JSON", "This is only a giveaway post with https://example.test")

    assert result.providers == []
    assert result.links == ["https://example.test"]
    assert result.warnings


def test_parser_redacts_secret_like_strings_from_public_urls():
    source = "Register https://example.test/signup?api_key=sk-query-secret-1234567890"
    result = parse_model_response('{"providers":[],"links":[]}', source)
    public = result.to_public()

    assert "sk-query-secret-1234567890" not in repr(public)
    assert "api_key=%5BREDACTED%5D" in public["links"][0]


def test_local_runtime_uses_injected_model_and_extracts_json_only(tmp_path: Path):
    manager = LocalModelManager(tmp_path, artifact=artifact_for(b"local"), opener=lambda _r, **_k: FakeResponse(b"local"))
    manager.ensure_model()
    seen = {}

    class FakeLlama:
        def create_chat_completion(self, *, messages, **kwargs):
            seen["messages"] = messages
            seen["kwargs"] = kwargs
            return {"choices": [{"message": {"content": '{"providers":[],"links":[]}'}}]}

    runtime = LocalModelRuntime(manager, model_factory=lambda *_args, **_kwargs: FakeLlama())
    result = runtime.analyze("post text must stay local")

    assert result.providers == []
    assert "post text must stay local" in str(seen["messages"])
    assert seen["kwargs"]["temperature"] == 0.0


def test_local_runtime_cancelled_before_inference_does_not_call_model(tmp_path: Path):
    manager = LocalModelManager(tmp_path, artifact=artifact_for(b"local"), opener=lambda _r, **_k: FakeResponse(b"local"))
    manager.ensure_model()
    called = []
    runtime = LocalModelRuntime(manager, model_factory=lambda *_a, **_k: called.append(True))
    cancelled = threading.Event()
    cancelled.set()

    with pytest.raises(RuntimeError, match="отмен"):
        runtime.analyze("post text", cancel_event=cancelled)
    assert called == []


def test_local_import_saves_provider_and_model_metadata_but_not_posted_credentials(controller, fake_keyring):
    source = (
        "Provider: ExampleAI\nAdapter: openai\nBase URL: https://api.example.test/v1\n"
        "Model: qwen-coder-32b\nKey: sk-local-import-secret-123456\n"
        "Register: https://api.example.test/signup"
    )
    output = '''{"providers":[{"name":"ExampleAI","adapter":"openai","protocol":"openai",
      "base_url":"https://api.example.test/v1","api_keys":["sk-local-import-secret-123456"],
      "models":["qwen-coder-32b"],"categories":["Coding"],
      "registration_links":["https://api.example.test/signup"]}],"links":[]}'''
    analysis = parse_model_response(output, source)

    report = LocalImportService(controller).commit_metadata(analysis)

    assert len(report["imported"]) == 1
    assert report["imported"][0]["key_masks"] != ["sk-local-import-secret-123456"]
    assert report["imported"][0]["keys_saved"] == 0
    assert controller.get_registry().list_credentials() == []
    assert "sk-local-import-secret-123456" not in fake_keyring.data.values()
    canary = b"sk-local-import-secret-123456"
    assert canary not in (controller.root / "database" / "router.db").read_bytes()
    for path in controller.root.rglob("*"):
        if path.is_file() and path.suffix.lower() in {".json", ".yaml", ".yml", ".log", ".txt"}:
            assert canary not in path.read_bytes()
    provider = next(p for p in controller.get_registry().list_providers() if p["name"] == "ExampleAI")
    assert provider["registration_links"] == ["https://api.example.test/signup"]
    assert "https://api.example.test/signup" in controller.get_registry().list_assistant_links()
    candidates = controller.get_registry().list_assistant_model_candidates(provider["id"])
    assert [item["model_id"] for item in candidates] == ["qwen-coder-32b"]
    assert "Coding" in candidates[0]["categories"]
    assert controller.get_registry().list_models(include_inactive=True) == []


def test_local_import_preserves_signup_provider_without_api_key(controller):
    source = "Example service; OpenAI-compatible API: https://provider.example/v1; register https://provider.example/signup"
    output = '''{"providers":[{"name":"Example service","adapter":"openai","protocol":"openai",
      "base_url":"https://provider.example/v1","api_keys":[],"models":[],
      "registration_links":["https://provider.example/signup"]}],
      "links":["https://provider.example/signup"]}'''
    result = LocalImportService(controller).commit_metadata(parse_model_response(output, source))

    assert result["imported"][0]["provider"] == "Example service"
    assert result["imported"][0]["keys_saved"] == 0
    assert controller.get_registry().list_credentials() == []
    assert controller.get_registry().list_provider_links(result["imported"][0]["provider_id"]) == [
        "https://provider.example/signup",
    ]


def test_assistant_processes_pasted_post_and_imports_disabled_before_returning_report(controller, monkeypatch):
    assistant = LocalAdminAssistant(controller, model_factory=lambda *_a, **_k: None)
    source = (
        "Provider: LocalProcess\nAdapter: openai\nBase URL: https://local.example/v1\n"
        "Model: local-chat\nKey: sk-process-post-key-123456\nRegister: https://local.example/signup"
    )
    analysis = parse_model_response('''{"providers":[{"name":"LocalProcess","adapter":"openai",
        "protocol":"openai","base_url":"https://local.example/v1",
        "api_keys":["sk-process-post-key-123456"],"models":["local-chat"],
        "registration_links":["https://local.example/signup"]}],"links":[]}''', source)
    monkeypatch.setattr(assistant.runtime, "analyze", lambda *_a, **_k: analysis)

    report = assistant.process_post(source)

    assert report["import_summary"]["credentials_created"] == 0
    assert report["import_summary"]["keys_found"] == 1
    assert report["import_summary"]["keys_saved"] == 0
    assert report["import_summary"]["connections_enabled"] == 0
    assert report["import_summary"]["links_saved"] == 2
    assert "https://local.example/signup" in report["saved_links"]
    assert report["providers"][0]["api_key_masks"]
    assert "sk-process-post-key-123456" not in repr(report)
    assert controller.get_registry().list_credentials() == []


def test_parser_extracts_labeled_models_and_base_url_without_misnaming_provider():
    source = """**Модели**
`gemini-3.8-flash`
`qwen3.8-omni-flash`
`deepseek-v4-pro`
`deepseek-v4.1-flash`
`glm-5.4`
`glm-5.3`
`glm-5.3-flash`
`kimi-k3`
`deepseek-v4.1-flash-1017`
🖥️ **Базовый URL**
`https://api.samp.team/v1`
🔑 **Ключ**
`sk-test-EXAMPLE-ONLY-0123456789`"""

    result = parse_model_response('{"providers":[{"name":"gemini-3.8-flash","models":["gemini-3.8-flash"]}]}', source)
    assert len(result.providers) == 1
    provider = result.providers[0]
    assert provider.name.casefold() not in {model.casefold() for model in provider.models}
    assert provider.base_url == "https://api.samp.team/v1"
    assert provider.adapter == "openai"
    assert provider.models == [
        "gemini-3.8-flash", "qwen3.8-omni-flash", "deepseek-v4-pro",
        "deepseek-v4.1-flash", "glm-5.4", "glm-5.3", "glm-5.3-flash",
        "kimi-k3", "deepseek-v4.1-flash-1017",
    ]
    assert provider.api_keys == ["sk-test-EXAMPLE-ONLY-0123456789"]
    assert "sk-test-EXAMPLE-ONLY-0123456789" not in repr(result.to_public())
    assert any("проверьте" in warning.casefold() or "совместим" in warning.casefold()
               for warning in result.warnings)


def test_explicit_post_model_list_is_persisted_without_persisting_its_key(controller, fake_keyring):
    source = """**Модели**
`gemini-3.8-flash`
`qwen3.8-omni-flash`
**Базовый URL**
`https://api.samp.team/v1`
**Ключ**
`sk-test-NOT-A-REAL-KEY-0123456789`"""
    analysis = parse_model_response("{}", source)

    result = LocalImportService(controller).commit_metadata(analysis)

    assert result["credentials_saved"] == 0
    assert len(result["imported"]) == 1
    provider = result["imported"][0]
    assert provider["provider"] == "Samp Team"
    assert provider["model_candidates"] == ["gemini-3.8-flash", "qwen3.8-omni-flash"]
    assert controller.get_registry().list_assistant_model_candidates(provider["provider_id"])
    assert controller.get_registry().list_credentials() == []
    assert "sk-test-NOT-A-REAL-KEY-0123456789" not in fake_keyring.data.values()
    db = (controller.root / "database" / "router.db").read_bytes()
    assert b"sk-test-NOT-A-REAL-KEY-0123456789" not in db
