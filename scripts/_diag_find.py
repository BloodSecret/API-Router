import sys
from pathlib import Path
sys.path.insert(0, r"C:\AI-Router")

sys.frozen = True
sys.executable = r"C:\AI-Router\dist\SelfCharmRouter\SelfCharmRouter.exe"

from app.core.server import find_litellm_executable
print("resolved:", find_litellm_executable())

base = Path(sys.executable).resolve().parent
print("base:", base)
for d in [base, base / "_internal", base.parent / "SelfCharmRouterProxy", base.parent]:
    cand = d / "SelfCharmRouterProxy.exe"
    print(d, "->", cand.exists())

