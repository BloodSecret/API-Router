"""Интеграционная проверка локального Proxy без обращения к upstream API."""
from __future__ import annotations

import time


def test_litellm_is_a_separate_process_and_stops(controller, fake_keyring):
    route = controller.add_route("openai", "gpt-4o", "sk-local-smoke-only")
    controller.start_server()
    try:
        deadline = time.time() + 60
        while time.time() < deadline and controller.server.state not in {"Работает", "Ошибка"}:
            time.sleep(0.2)
        assert controller.server.state == "Работает", controller.server.log_lines()[-20:]
        assert controller.server.pid is not None
        assert controller.server.pid != __import__("os").getpid()
        health_deadline = time.time() + 12
        healthy, message = False, "health-check не выполнен"
        while time.time() < health_deadline:
            healthy, message = controller.server.check_health(controller.load_settings(), timeout=3)
            if healthy:
                break
            time.sleep(0.2)
        assert healthy, message
    finally:
        controller.stop_server()
    assert controller.server.pid is None
    assert controller.server.state == "Остановлен"
    assert controller.secrets.get_api_key(route.env_name) == "sk-local-smoke-only"
