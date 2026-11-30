"""Полный цикл на собранных exe:

1) Запускаем GUI-exe (он поднимает LiteLLM через SelfCharmRouterProxy.exe).
2) Проверяем health-check и /v1/models.
3) Закрываем GUI-exe и убеждаемся, что процесс LiteLLM остановлен.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

GUI_EXE = r"C:\AI-Router\dist\SelfCharmRouter\SelfCharmRouter.exe"
PORT = "4455"

work = Path(tempfile.mkdtemp(prefix="full-cycle-"))

# Кладём рядом с exe рабочие файлы: конфиг с одним подключением.
base = Path(GUI_EXE).resolve().parent
routes = [
    {
        "provider": "OpenAI",
        "litellm_model": "openai/gpt-4o",
        "env_name": "ROUTE_KEY_0001",
        "api_base": "",
        "model_alias": "unified",
        "enabled": True,
        "capability": "chat",
    }
]
(base / "routes.json").write_text(json.dumps(routes, ensure_ascii=False, indent=2), encoding="utf-8")
(base / "settings.json").write_text(
    json.dumps(
        {
            "host": "127.0.0.1",
            "port": int(PORT),
            "routing_strategy": "simple-shuffle",
            "num_retries": 2,
            "auto_start_server": True,
            "manual_route_env": "",
        },
        ensure_ascii=False,
        indent=2,
    ),
    encoding="utf-8",
)

# Ключ кладём в Credential Manager (служебный, для теста запуска).
import keyring
SERVICE = "SelfCharm-LiteLLM"
keyring.set_password(SERVICE, "ROUTE_KEY_0001", "sk-test-dummy-key-0001")

env = os.environ.copy()
env["PYTHONIOENCODING"] = "utf-8"

proc = subprocess.Popen([GUI_EXE], env=env, cwd=str(base))
print("GUI pid:", proc.pid)

ok = False
for _ in range(90):
    time.sleep(1)
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/health/liveliness", timeout=2) as r:
            if r.status == 200:
                ok = True
                break
    except Exception:
        pass
    if proc.poll() is not None:
        print("GUI exited early:", proc.returncode)
        break

print("LITELLM HEALTH VIA GUI-EXE:", ok)

if ok:
    try:
        req = urllib.request.Request(
            f"http://127.0.0.1:{PORT}/v1/models",
            headers={"Authorization": "Bearer sk-test-dummy-key-0001"},
        )
        with urllib.request.urlopen(req, timeout=5) as r:
            data = json.loads(r.read().decode("utf-8"))
        print("MODELS:", [m.get("id") for m in data.get("data", [])])
    except Exception as exc:
        print("MODELS ERROR:", exc)

# Закрываем GUI - он должен остановить процесс LiteLLM.
proc.terminate()
try:
    proc.wait(timeout=25)
except Exception:
    proc.kill()

time.sleep(3)
leftover = subprocess.run(
    ["tasklist", "/FI", "IMAGENAME eq SelfCharmRouterProxy.exe"],
    capture_output=True, text=True,
).stdout
alive_proxy = "SelfCharmRouterProxy.exe" in leftover
print("PROXY STILL RUNNING AFTER GUI CLOSE:", alive_proxy)

keyring.delete_password(SERVICE, "ROUTE_KEY_0001")
(base / "routes.json").unlink(missing_ok=True)
(base / "settings.json").unlink(missing_ok=True)
shutil.rmtree(work, ignore_errors=True)

sys.exit(0 if (ok and not alive_proxy) else 1)

