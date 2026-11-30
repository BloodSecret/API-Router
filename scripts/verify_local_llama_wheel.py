"""Fail closed if the locally compiled, AVX2/no-AVX512 CPU wheel was altered."""

from __future__ import annotations

import hashlib
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
WHEEL = ROOT / "vendor" / "llama_cpp_python-0.3.38-py3-none-win_amd64.whl"
EXPECTED_SHA256 = "d9de746e2e0c5a7e04fbdd01d5f023e9773965e92700e407635d3e298df3f1d4"


def main() -> int:
    if not WHEEL.is_file():
        raise SystemExit(f"Missing local CPU wheel: {WHEEL}")
    digest = hashlib.sha256()
    with WHEEL.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    actual = digest.hexdigest()
    if actual != EXPECTED_SHA256:
        raise SystemExit(f"Unsafe/incorrect llama-cpp-python wheel SHA-256: {actual}")
    print(f"Verified local AVX2/no-AVX512 CPU wheel: {actual}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
