import json, sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
f = Path(r"C:\Users\0wlnz\.codex\sessions\2026\11\17\rollout-2026-11-17T20-27-03-01a1ea8c-426c-7302-8aa8-94fdaf592967.jsonl")
for line in f.read_text(encoding="utf-8").splitlines():
    line = line.strip()
    if not line:
        continue
    try:
        obj = json.loads(line)
    except Exception:
        continue
    typ = obj.get("type", "")
    payload = obj.get("payload", {})
    if typ in ("response_item",) and payload.get("type") == "message" and payload.get("role") == "assistant":
        content = payload.get("content", [])
        text = "".join(c.get("text", "") for c in content if isinstance(c, dict) and c.get("type") == "output_text")
        if text.strip():
            print("=== assistant message ===")
            print(text)
            print()
