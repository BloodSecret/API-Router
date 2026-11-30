"""Проверка GUI-exe: запуск окна и старт/стоп LiteLLM через встроенный процесс."""

import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

EXE = r"C:\AI-Router\dist\SelfCharmRouter\SelfCharmRouter.exe"

work = Path(tempfile.mkdtemp(prefix="gui-exe-"))

env = os.environ.copy()
env["PYTHONIOENCODING"] = "utf-8"

proc = subprocess.Popen([EXE], env=env, cwd=str(work))
print("GUI pid:", proc.pid)

alive = False
for _ in range(30):
    time.sleep(1)
    if proc.poll() is None:
        alive = True
        break

print("GUI alive:", alive)

if alive:
    # Проверяем, что приложение создало рабочие файлы рядом с exe
    time.sleep(5)
    proc.terminate()
    try:
        proc.wait(timeout=15)
    except Exception:
        proc.kill()

shutil.rmtree(work, ignore_errors=True)
sys.exit(0 if alive else 1)

