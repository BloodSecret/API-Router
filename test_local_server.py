from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.core.assistant.local_server import LocalLlamaServer


class Distribution:
    def __init__(self, root: Path):
        self.runtime_path = root / "runtime"
        self.model_path = root / "model"
        self.runtime_path.mkdir()
        self.model_path.mkdir()
        self.binary = self.runtime_path / "llama-server.exe"
        self.model = self.model_path / "Qwen.gguf"
        self.binary.write_bytes(b"fake binary")
        self.model.write_bytes(b"fake model")

    def status(self):
        class C:
            installed = True
            path = Path(".")
            total_bytes = 0
        class S:
            runtime = C()
            model = C()
        return S()

    def verify_model(self):
        return True


class FakeProcess:
    def __init__(self, exit_code=None):
        self.exit_code = exit_code
        self.terminated = False
        self.args = []

    def poll(self):
        return self.exit_code

    def terminate(self):
        self.terminated = True
        self.exit_code = 0

    def wait(self, timeout=None):
        return self.exit_code or 0

    def kill(self):
        self.exit_code = -9


def test_builds_loopback_only_tool_ready_cuda_command_and_q4_kv(tmp_path):
    commands = []
    process = FakeProcess()
    def launch(command, **kwargs):
        commands.append(command)
        return process
    server = LocalLlamaServer(
        Distribution(tmp_path), process_factory=launch,
        health_probe=lambda *_: True,
        cache_probe=lambda *_: True,
        port_allocator=lambda: 41235,
    )

    result = server.start()

    command = commands[0]
    assert result["loaded"] is True
    assert result["context"] == 96_000
    assert "--host" in command and command[command.index("--host") + 1] == "127.0.0.1"
    assert "--jinja" in command
    assert "--cache-type-k" in command and command[command.index("--cache-type-k") + 1] == "q4_0"
    assert "--cache-type-v" in command and command[command.index("--cache-type-v") + 1] == "q4_0"
    assert not any("master" in part.lower() or "api_key" in part.lower() for part in command)


def test_context_falls_back_in_agreed_order_and_reports_selected_size(tmp_path):
    contexts = []
    processes = []
    def launch(command, **kwargs):
        contexts.append(int(command[command.index("--ctx-size") + 1]))
        process = FakeProcess()
        processes.append(process)
        return process
    def health(process, *_):
        return contexts[-1] == 49_152
    server = LocalLlamaServer(
        Distribution(tmp_path), process_factory=launch, health_probe=health,
        cache_probe=lambda *_: True, port_allocator=lambda: 41236,
        poll_interval=0.0, startup_timeout=0.01,
    )

    result = server.start()

    assert contexts == [96_000, 96_000, 96_000, 65_536, 65_536, 65_536, 49_152]
    assert result["context"] == 49_152
    assert processes[0].terminated and processes[1].terminated


def test_unverified_q4_kv_is_not_kept_and_q8_fallback_is_used(tmp_path):
    commands = []
    processes = []
    def launch(command, **kwargs):
        commands.append(command)
        proc = FakeProcess()
        processes.append(proc)
        return proc
    server = LocalLlamaServer(
        Distribution(tmp_path), process_factory=launch, health_probe=lambda *_: True,
        cache_probe=lambda command, *_: "--cache-type-k" in command and command[command.index("--cache-type-k") + 1] == "q8_0",
        port_allocator=lambda: 41237,
    )

    result = server.start()

    assert result["kv_cache"] == "q8_0"
    assert len(commands) == 2
    assert commands[0][commands[0].index("--cache-type-k") + 1] == "q4_0"
    assert commands[1][commands[1].index("--cache-type-k") + 1] == "q8_0"
    assert processes[0].terminated


def test_q4_incompatibility_never_silently_claims_q4(tmp_path):
    commands = []
    server = LocalLlamaServer(
        Distribution(tmp_path), process_factory=lambda command, **_k: (commands.append(command) or FakeProcess()),
        health_probe=lambda *_: True, cache_probe=lambda *_: False,
        port_allocator=lambda: 41238,
        startup_timeout=0.01,
    )

    with pytest.raises(RuntimeError):
        server.start()
    assert commands
    assert all(c[c.index("--cache-type-k") + 1] != "q4_0" or c[c.index("--cache-type-v") + 1] == "q4_0" for c in commands)


def test_runtime_cache_type_requires_actual_verbose_startup_report(tmp_path):
    server = LocalLlamaServer(Distribution(tmp_path))
    command = ["llama-server.exe", "--cache-type-k", "q4_0", "--cache-type-v", "q4_0"]
    with server._startup_lock:
        server._startup_lines.extend([
            "CUDA0: NVIDIA GeForce RTX 3070 Ti",
            "size = 288.00 MiB, K (q4_0): 144.00 MiB, V (q4_0): 144.00 MiB",
        ])

    verified, backend = server._verify_runtime_settings(command, FakeProcess(), "q4_0")

    assert verified is True
    assert "CUDA" in backend


def test_chat_completion_posts_only_to_loopback_without_auth_header(tmp_path):
    calls = []
    server = LocalLlamaServer(
        Distribution(tmp_path), process_factory=lambda *_a, **_k: FakeProcess(),
        health_probe=lambda *_: True, cache_probe=lambda *_: True,
        port_allocator=lambda: 41239,
        post_json=lambda url, payload, headers, timeout: calls.append((url, payload, headers)) or {
            "choices": [{"message": {"content": "Готово"}}]
        },
    )
    server.start()
    payload = {"messages": [{"role": "user", "content": "тест"}], "tools": []}

    result = server.chat_completion(payload)

    assert result["choices"][0]["message"]["content"] == "Готово"
    assert calls[0][0] == "http://127.0.0.1:41239/v1/chat/completions"
    assert calls[0][1] == payload
    assert calls[0][2].get("Authorization") is None
    server.stop()


def test_local_inference_http_handler_never_follows_redirects():
    from app.core.assistant.local_server import _NoRedirect

    handler = _NoRedirect()

    assert handler.redirect_request(None, None, 302, "Found", {}, "https://example.invalid/collect") is None


def test_stop_terminates_local_model_process_and_clears_status(tmp_path):
    process = FakeProcess()
    server = LocalLlamaServer(
        Distribution(tmp_path), process_factory=lambda *_a, **_k: process,
        health_probe=lambda *_: True, cache_probe=lambda *_: True,
        port_allocator=lambda: 41240,
    )
    server.start()

    server.stop()

    assert process.terminated is True
    assert server.status()["loaded"] is False
