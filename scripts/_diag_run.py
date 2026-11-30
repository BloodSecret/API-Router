import json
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
    "host": "127.0.0.1", "port": 4457, "routing_strategy": "simple-shuffle",
    "num_retries": 2, "auto_start_server": False, "manual_route_env": "",
}, indent=2), encoding="utf-8")

import keyring
keyring.set_password("SelfCharm-LiteLLM", "ROUTE_KEY_0001", "sk-test-dummy-key-0001")

proc = subprocess.Popen([GUI_EXE, "--diagnose"], cwd=str(base))
for _ in range(70):
    time.sleep(1)
    if proc.poll() is not None:
        break

log = base / "diagnose.log"
if log.exists():
    print(log.read_text(encoding="utf-8", errors="replace"))
else:
    print("no diagnose.log, exit code:", proc.poll())

keyring.delete_password("SelfCharm-LiteLLM", "ROUTE_KEY_0001")

