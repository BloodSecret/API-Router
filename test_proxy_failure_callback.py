from __future__ import annotations

import json
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from app.core.models import RouterSettings


class RateLimitedHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/fail-a/"):
            models = ["vendor-a-sonnet"]
        elif self.path.startswith("/success/"):
            models = ["vendor-b-sonnet"]
        elif self.path.startswith("/opencodex/"):
            models = ["chat-model", "tool-model", "stream-model"]
        else:
            models = []
        payload = json.dumps({"data": [{"id": model} for model in models]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        try:
            request = json.loads(body)
        except (ValueError, TypeError):
            request = {}
        self.server.request_count = getattr(self.server, "request_count", 0) + 1
        self.server.path_counts = getattr(self.server, "path_counts", {})
        self.server.path_counts[self.path] = self.server.path_counts.get(self.path, 0) + 1
        if self.path.startswith("/success/"):
            body = json.dumps({"id": "local-success", "object": "chat.completion",
                               "choices": [{"index": 0, "message": {"role": "assistant", "content": "ok"},
                                            "finish_reason": "stop"}]})
            payload = body.encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return
        if self.path.startswith("/opencodex/") and request.get("model") == "stream-model" and request.get("stream"):
            chunks = [
                {"id": "chatcmpl-stream", "object": "chat.completion.chunk", "created": 1,
                 "model": "stream-model", "choices": [{"index": 0,
                 "delta": {"role": "assistant", "content": "streamed"}, "finish_reason": None}]},
                {"id": "chatcmpl-stream", "object": "chat.completion.chunk", "created": 1,
                 "model": "stream-model", "choices": [{"index": 0, "delta": {"content": " answer"},
                 "finish_reason": None}]},
                {"id": "chatcmpl-stream", "object": "chat.completion.chunk", "created": 1,
                 "model": "stream-model", "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]},
            ]
            payload = "".join("data: " + json.dumps(chunk) + "\n\n" for chunk in chunks) + "data: [DONE]\n\n"
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(payload.encode())
            self.wfile.flush()
            return
        if self.path.startswith("/opencodex/") and request.get("model") == "tool-model":
            payload = json.dumps({
                "id": "chatcmpl-tool", "object": "chat.completion",
                "choices": [{
                    "index": 0,
                    "message": {
                        "role": "assistant", "content": None,
                        "tool_calls": [{"id": "call-local-1", "type": "function", "function": {
                            "name": "read_file", "arguments": json.dumps({"path": "src/main.py"})
                        }}],
                    },
                    "finish_reason": "tool_calls",
                }],
            }).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return
        if self.path.startswith("/opencodex/") and request.get("model") == "chat-model":
            payload = json.dumps({"id": "chatcmpl-text", "object": "chat.completion",
                "choices": [{"index": 0, "message": {"role": "assistant", "content": "OpenCodex compatible"},
                "finish_reason": "stop"}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return
        body = json.dumps({"error": {"message": "local test quota", "type": "rate_limit_error"}}).encode()
        self.send_response(429)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, _format, *_args):
        return


def _free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def test_litellm_failure_callback_updates_exact_registry_source(controller, fake_keyring):
    upstream = ThreadingHTTPServer(("127.0.0.1", 0), RateLimitedHandler)
    thread = threading.Thread(target=upstream.serve_forever, daemon=True)
    thread.start()
    try:
        provider = controller.create_provider({
            "name": "Local 429", "adapter": "openai",
            "base_url": f"http://127.0.0.1:{upstream.server_port}/v1",
            "protocol": "openai",
        })
        credential = controller.create_credential({
            "provider_id": provider["id"], "name": "429 key", "model": "gpt-4o",
            "api_key": "sk-local-callback-test",
        })
        settings = controller.load_settings()
        settings.port = _free_port()
        controller.save_settings(settings)
        controller.start_server()
        try:
            deadline = time.time() + 60
            while time.time() < deadline and controller.server.state not in {"Работает", "Ошибка"}:
                time.sleep(0.2)
            assert controller.server.state == "Работает", controller.server.log_lines()[-25:]
            master = controller.master_key()
            url = f"http://127.0.0.1:{settings.port}/v1/chat/completions"
            body = json.dumps({"model": "gpt-4o", "messages": [{"role": "user", "content": "hello"}]}).encode()
            for _ in range(5):
                request = Request(url, data=body, method="POST", headers={
                    "Authorization": f"Bearer {master}", "Content-Type": "application/json",
                })
                try:
                    urlopen(request, timeout=15).read()
                except HTTPError:
                    pass
                    deadline = time.time() + 3
                while time.time() < deadline:
                    controller.event_monitor.process()
                    source = next(s for m in controller.get_registry().list_models(include_inactive=True)
                                  for s in m["sources"] if s["credential_id"] == credential["id"])
                    if source["consecutive_errors"] >= _ + 1:
                        break
                    time.sleep(0.1)
            assert source["consecutive_errors"] >= 5
            assert source["status"] == "cooldown"
            event_text = (controller.root / "runtime" / "events.jsonl").read_text(encoding="utf-8")
            assert "sk-local-callback-test" not in event_text
            assert master not in event_text
        finally:
            controller.stop_server()
    finally:
        upstream.shutdown()
        upstream.server_close()


def test_proxy_fails_over_in_priority_order_between_key_model_pairs(controller, fake_keyring):
    upstream = ThreadingHTTPServer(("127.0.0.1", 0), RateLimitedHandler)
    thread = threading.Thread(target=upstream.serve_forever, daemon=True)
    thread.start()
    try:
        bad_provider = controller.create_provider({
            "name": "Primary local 429", "adapter": "openai",
            "base_url": f"http://127.0.0.1:{upstream.server_port}/fail/v1", "protocol": "openai",
        })
        good_provider = controller.create_provider({
            "name": "Backup local success", "adapter": "openai",
            "base_url": f"http://127.0.0.1:{upstream.server_port}/success/v1", "protocol": "openai",
        })
        bad = controller.create_credential({"provider_id": bad_provider["id"], "name": "primary",
                                            "priority": 0, "model": "gpt-4o", "api_key": "sk-primary"})
        good = controller.create_credential({"provider_id": good_provider["id"], "name": "backup",
                                             "priority": 10, "model": "gpt-4o", "api_key": "sk-backup"})
        registry = controller.get_registry()
        logical = next(m for m in registry.list_models() if any(
            s["credential_id"] == bad["id"] for s in m["sources"]
        ))
        assert {s["credential_id"] for s in logical["sources"]} == {bad["id"], good["id"]}
        settings = controller.load_settings()
        settings.port = _free_port()
        controller.save_settings(settings)
        controller.start_server()
        try:
            deadline = time.time() + 60
            while time.time() < deadline and controller.server.state not in {"Работает", "Ошибка"}:
                time.sleep(0.2)
            assert controller.server.state == "Работает", controller.server.log_lines()[-25:]
            request = Request(
                f"http://127.0.0.1:{settings.port}/v1/chat/completions",
                data=json.dumps({"model": "gpt-4o", "messages": [{"role": "user", "content": "hello"}]}).encode(),
                method="POST", headers={"Authorization": f"Bearer {controller.master_key()}",
                                          "Content-Type": "application/json"},
            )
            with urlopen(request, timeout=30) as response:
                payload = json.loads(response.read())
                assert response.status == 200
            assert payload["choices"][0]["message"]["content"] == "ok"
            assert upstream.path_counts.get("/fail/v1/chat/completions", 0) == 1, upstream.path_counts
            assert upstream.path_counts.get("/success/v1/chat/completions", 0) == 1, upstream.path_counts
            assert sum(upstream.path_counts.values()) == upstream.path_counts["/fail/v1/chat/completions"] + 1
            controller.event_monitor.process()
            sources = [s for m in controller.get_registry().list_models(include_inactive=True) for s in m["sources"]]
            assert next(s for s in sources if s["credential_id"] == bad["id"])["consecutive_errors"] == 1
            assert next(s for s in sources if s["credential_id"] == good["id"])["consecutive_errors"] == 0
        finally:
            controller.stop_server()
    finally:
        upstream.shutdown()
        upstream.server_close()


def test_manually_merged_provider_models_are_listed_and_answer_through_one_id(controller, fake_keyring):
    """A public logical alias routes across manually merged, differently named models."""
    upstream = ThreadingHTTPServer(("127.0.0.1", 0), RateLimitedHandler)
    thread = threading.Thread(target=upstream.serve_forever, daemon=True)
    thread.start()
    try:
        primary_provider = controller.create_provider({
            "name": "Provider A", "adapter": "openai",
            "base_url": f"http://127.0.0.1:{upstream.server_port}/fail-a/v1", "protocol": "openai",
        })
        backup_provider = controller.create_provider({
            "name": "Provider B", "adapter": "openai",
            "base_url": f"http://127.0.0.1:{upstream.server_port}/success/v1", "protocol": "openai",
        })
        primary = controller.create_credential({
            "provider_id": primary_provider["id"], "name": "A key", "priority": 0,
            "api_key": "sk-provider-a-test",
        })
        backup = controller.create_credential({
            "provider_id": backup_provider["id"], "name": "B key", "priority": 10,
            "api_key": "sk-provider-b-test",
        })
        primary_discovery = controller.discover_models(primary["id"], complete=False)
        backup_discovery = controller.discover_models(backup["id"], complete=False)
        assert primary_discovery[primary["id"]]["added"] == 1
        assert backup_discovery[backup["id"]]["added"] == 1

        registry = controller.get_registry()
        models = registry.list_models()
        primary_model = next(m for m in models if any(s["credential_id"] == primary["id"] for s in m["sources"]))
        backup_model = next(m for m in models if any(s["credential_id"] == backup["id"] for s in m["sources"]))
        registry.merge_models(primary_model["id"], backup_model["id"])
        registry.rename_model(primary_model["id"], "Sonnet 5.5")
        registry.add_alias(primary_model["id"], "sonnet-5.5")

        settings = controller.load_settings()
        settings.port = _free_port()
        controller.save_settings(settings)
        controller.start_server()
        try:
            deadline = time.time() + 60
            while time.time() < deadline and controller.server.state not in {"Работает", "Ошибка"}:
                time.sleep(0.2)
            assert controller.server.state == "Работает", controller.server.log_lines()[-25:]

            headers = {"Authorization": f"Bearer {controller.master_key()}"}
            models_request = Request(f"http://127.0.0.1:{settings.port}/v1/models", headers=headers)
            with urlopen(models_request, timeout=15) as response:
                listed = json.loads(response.read())
            assert "sonnet-5.5" in {item["id"] for item in listed["data"]}

            request = Request(
                f"http://127.0.0.1:{settings.port}/v1/chat/completions",
                data=json.dumps({"model": "sonnet-5.5", "messages": [{"role": "user", "content": "hello"}]}).encode(),
                method="POST", headers={**headers, "Content-Type": "application/json"},
            )
            with urlopen(request, timeout=30) as response:
                payload = json.loads(response.read())
                assert response.status == 200
            assert payload["choices"][0]["message"]["content"] == "ok"
            assert upstream.path_counts.get("/fail-a/v1/chat/completions", 0) == 1
            assert upstream.path_counts.get("/success/v1/chat/completions", 0) == 1

            controller.event_monitor.process()
            final = registry.get_model(primary_model["id"])
            assert final["name"] == "Sonnet 5.5"
            assert {s["model_id"] for s in final["sources"]} == {"vendor-a-sonnet", "vendor-b-sonnet"}
        finally:
            controller.stop_server()
    finally:
        upstream.shutdown()
        upstream.server_close()


def test_opencodex_custom_provider_chat_streaming_and_tool_calls(controller, fake_keyring):
    """OpenCodex Custom/openai-chat wire protocol works through the local Router."""
    upstream = ThreadingHTTPServer(("127.0.0.1", 0), RateLimitedHandler)
    thread = threading.Thread(target=upstream.serve_forever, daemon=True)
    thread.start()
    try:
        provider = controller.create_provider({
            "name": "OpenCodex local upstream", "adapter": "openai",
            "base_url": f"http://127.0.0.1:{upstream.server_port}/opencodex/v1", "protocol": "openai",
        })
        credential = controller.create_credential({
            "provider_id": provider["id"], "name": "OpenCodex source", "api_key": "sk-opencodex-upstream-test",
        })
        discovered = controller.discover_models(credential["id"], complete=False)
        assert discovered[credential["id"]]["active"] == 3

        settings = controller.load_settings()
        settings.port = _free_port()
        controller.save_settings(settings)
        controller.start_server()
        try:
            deadline = time.time() + 60
            while time.time() < deadline and controller.server.state not in {"Работает", "Ошибка"}:
                time.sleep(0.2)
            assert controller.server.state == "Работает", controller.server.log_lines()[-25:]
            base = f"http://127.0.0.1:{settings.port}"
            headers = {"Authorization": f"Bearer {controller.master_key()}", "Content-Type": "application/json"}

            with urlopen(Request(base + "/v1/models", headers=headers), timeout=15) as response:
                model_ids = {item["id"] for item in json.loads(response.read())["data"]}
            assert {"chat-model", "tool-model", "stream-model"} <= model_ids

            def send(payload):
                request = Request(base + "/v1/chat/completions", data=json.dumps(payload).encode(),
                                  method="POST", headers=headers)
                return urlopen(request, timeout=20)

            with send({"model": "chat-model", "messages": [{"role": "user", "content": "hello"}]}) as response:
                assert json.loads(response.read())["choices"][0]["message"]["content"] == "OpenCodex compatible"

            with send({"model": "tool-model", "messages": [{"role": "user", "content": "read src/main.py"}],
                       "tools": [{"type": "function", "function": {"name": "read_file",
                                   "parameters": {"type": "object", "properties": {"path": {"type": "string"}}}}}]}) as response:
                call = json.loads(response.read())["choices"][0]["message"]["tool_calls"][0]
                assert call["function"]["name"] == "read_file"
                assert json.loads(call["function"]["arguments"]) == {"path": "src/main.py"}

            with send({"model": "stream-model", "stream": True,
                       "messages": [{"role": "user", "content": "stream"}]}) as response:
                stream = response.read().decode("utf-8")
                assert response.headers.get_content_type() == "text/event-stream"
                assert "streamed" in stream and " answer" in stream and "data: [DONE]" in stream
            assert upstream.path_counts.get("/opencodex/v1/chat/completions", 0) == 3
        finally:
            controller.stop_server()
    finally:
        upstream.shutdown()
        upstream.server_close()
