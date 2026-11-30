from __future__ import annotations

from types import SimpleNamespace

from app.core.agent.local_admin import LocalRouterAssistant
from app.core.agent.router_agent import AgentResult


class FakeDistribution:
    def __init__(self):
        self.installed = False

    def status(self):
        state = SimpleNamespace(installed=self.installed, total_bytes=10)
        return SimpleNamespace(runtime=state, model=state)

    def install_runtime(self, *, cancel=None, progress=None):
        self.installed = True

    def install_model(self, *, cancel=None, progress=None):
        self.installed = True


class FakeServer:
    def __init__(self, distribution):
        self.distribution = distribution
        self.started = False
        self.requests = []

    def status(self):
        return {"loaded": self.started, "installed": self.distribution.installed}

    def prepare(self, *, progress=None, cancel_event=None):
        self.distribution.install_runtime(cancel=cancel_event, progress=progress)
        self.distribution.install_model(cancel=cancel_event, progress=progress)
        return self.start(cancel_event=cancel_event, progress=progress)

    def start(self, *, cancel_event=None, progress=None):
        self.started = True
        return self.status()

    def stop(self):
        self.started = False

    def chat_completion(self, payload, *, timeout=600.0):
        self.requests.append(payload)
        return {"choices": [{"message": {"content": "Провайдер добавлен.", "tool_calls": []}}]}


def test_local_agent_prepares_server_and_sends_only_redacted_text_to_qwen(controller):
    distribution = FakeDistribution()
    server = FakeServer(distribution)
    captured = {}

    class CapturingAgent:
        def __init__(self, _controller, **kwargs):
            captured.update(kwargs)
            self._used_local_secret_candidates = {"secret_1"}

        def run(self, text, **_kwargs):
            captured["text"] = text
            return AgentResult("Провайдер добавлен.", 1, "qwen3.5-9b-local")

    assistant = LocalRouterAssistant(controller, distribution=distribution, server=server,
                                     agent_factory=CapturingAgent)
    key = "sk-test-local-secret-1234567890"

    result = assistant.run_task(f"Добавь провайдера Gemini. API key: {key}")

    assert server.started
    assert result["text"] == "Провайдер добавлен."
    serialized = repr(server.requests)
    assert key not in serialized
    assert "[СЕКРЕТ secret_1]" in captured["text"]
    assert captured["local_secret_candidates"] == {"secret_1": key}
    assert "create_credential_from_candidate" in captured["system_prompt"]


def test_local_assistant_status_and_stop_reflect_real_process(controller):
    distribution = FakeDistribution()
    server = FakeServer(distribution)
    assistant = LocalRouterAssistant(controller, distribution=distribution, server=server)

    assert assistant.status()["loaded"] is False
    assistant.prepare()
    assert assistant.status()["loaded"] is True
    assistant.stop()
    assert assistant.status()["loaded"] is False


def test_tool_actions_with_empty_qwen_final_answer_get_a_truthful_report(controller):
    distribution = FakeDistribution()
    server = FakeServer(distribution)

    class EmptyAfterToolsAgent:
        _used_local_secret_candidates = set()

        def __init__(self, _controller, **_kwargs):
            pass

        def run(self, _text, **_kwargs):
            return AgentResult("", 2, "qwen3.5-9b-local", tool_results=(
                {"provider": {"id": "test-provider", "name": "Test Provider"}},
                {"credential_name": "test key", "models_discovered": 0,
                 "discovery_needs_manual_check": True, "discovery_http_status": 403},
            ))

    assistant = LocalRouterAssistant(controller, distribution=distribution, server=server,
                                     agent_factory=EmptyAfterToolsAgent)

    result = assistant.run_task("Добавь проверенного провайдера")

    assert "подтвердил выполнение 2 операций" in result["text"]
    assert "не доказывает доступность модели" in result["text"]
    assert "Test Provider" in result["text"]
    assert "test key" in result["text"]
    assert "HTTP 403" in result["text"]
