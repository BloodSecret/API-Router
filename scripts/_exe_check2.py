import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

EXE = r"C:\AI-Router\dist\SelfCharmRouter.exe"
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

log = open(str(work / "out.log"), "w", encoding="utf-8")
proc = subprocess.Popen(
    [EXE, "--litellm-proxy", "--config", str(config), "--host", "127.0.0.1", "--port", "4321"],
    env=env,
    stdout=log,
    stderr=subprocess.STDOUT,
)

print("pid:", proc.pid)
for i in range(60):
    time.sleep(1)
    if proc.poll() is not None:
        print("exited, code:", proc.returncode)
        break

log.flush()
print("--- log tail ---")
print(Path(work / "out.log").read_text(encoding="utf-8", errors="replace")[-4000:])

proc.kill()

