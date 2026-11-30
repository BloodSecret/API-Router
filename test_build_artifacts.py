from __future__ import annotations

import importlib.util
from pathlib import Path


def test_local_llama_wheel_hash_verifies():
    script = Path(__file__).resolve().parents[1] / "scripts" / "verify_local_llama_wheel.py"
    spec = importlib.util.spec_from_file_location("verify_local_llama_wheel", script)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)

    assert module.main() == 0
