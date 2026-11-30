import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

EXE = r"C:\AI-Router\dist\SelfCharmRouterProxy\SelfCharmRouterProxy.exe"

work = Path(tempfile.mkdtemp(prefix="exe-check-"))
config = work / "config.yaml"
config.write_text(
    "model_list:\n"
    "  - model_name: unified\n"
    "    litellm_params:\n"
    "      model: openai/gpt-4o\n"
    "      api_key: os.environ/ROUTE_KEY_0001\n"
    "general_settings:\n"
    "  master_key: os.environ/LITELLM_MASTER_KEY\n",
    encoding="utf-8",
)

env = os.environ.copy()
env["ROUTE_KEY_0001"] = "sk-dummy"
env["LITELLM_MASTER_KEY"] = "sk-master-dummy"
env["PYTHONIOENCODING"] = "utf-8"

log_path = work / "out.log"
log_file = open(log_path, "w", encoding="utf-8")
proc = subprocess.Popen(
    [EXE, "--config", str(config), "--host", "127.0.0.1", "--port", "4321"],
    env=env, stdout=log_file, stderr=subprocess.STDOUT,
)

ok = False
for _ in range(60):
    time.sleep(1)
    try:
        with urllib.request.urlopen("http://127.0.0.1:4321/health/liveliness", timeout=2) as r:
            if r.status == 200:
                ok = True
                break
    except Exception:
        pass
    if proc.poll() is not None:
        break

print("EXE PROXY HEALTH OK:", ok, "| poll:", proc.poll())
proc.terminate()
try:
    proc.wait(timeout=15)
except Exception:
    proc.kill()
log_file.close()

if not ok:
    print("--- log tail ---")
    print(log_path.read_text(encoding="utf-8", errors="replace")[-4000:])

shutil.rmtree(work, ignore_errors=True)
sys.exit(0 if ok else 1)

