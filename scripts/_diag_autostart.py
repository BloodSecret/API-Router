"""Диагностика автозапуска в собранном GUI-exe: снимаем скриншот окна."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

GUI_EXE = r"C:\AI-Router\dist\SelfCharmRouter\SelfCharmRouter.exe"
base = Path(GUI_EXE).resolve().parent

routes = [{
    "provider": "OpenAI", "litellm_model": "openai/gpt-4o", "env_name": "ROUTE_KEY_0001",
    "api_base": "", "model_alias": "unified", "enabled": True, "capability": "chat",
}]
(base / "routes.json").write_text(json.dumps(routes, ensure_ascii=False, indent=2), encoding="utf-8")
(base / "settings.json").write_text(json.dumps({
    "host": "127.0.0.1", "port": 4456, "routing_strategy": "simple-shuffle",
    "num_retries": 2, "auto_start_server": True, "manual_route_env": "",
}, indent=2), encoding="utf-8")

import keyring
keyring.set_password("SelfCharm-LiteLLM", "ROUTE_KEY_0001", "sk-test-dummy-key-0001")

env = os.environ.copy()
env["PYTHONIOENCODING"] = "utf-8"
proc = subprocess.Popen([GUI_EXE], env=env, cwd=str(base))
print("pid", proc.pid)
time.sleep(25)

print("config.yaml exists:", (base / "config.yaml").exists())
if (base / "config.yaml").exists():
    print((base / "config.yaml").read_text(encoding="utf-8"))

print("--- processes ---")
print(subprocess.run(["tasklist", "/FI", "IMAGENAME eq SelfCharmRouterProxy.exe"],
                     capture_output=True, text=True).stdout)

proc.terminate()
try:
    proc.wait(timeout=20)
except Exception:
    proc.kill()

keyring.delete_password("SelfCharm-LiteLLM", "ROUTE_KEY_0001")

