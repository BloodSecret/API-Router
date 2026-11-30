"""Диагностика PE-зависимостей Qt6Core в собранном бандле."""

from __future__ import annotations

import sys
from pathlib import Path

import pefile

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

BASE = Path(r"C:\AI-Router\dist\SelfCharmRouter\_internal")
QT = BASE / "PySide6" / "Qt6Core.dll"


def exports(path: Path) -> set[str]:
    pe = pefile.PE(str(path), fast_load=True)
    pe.parse_data_directories(
        directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_EXPORT"]]
    )
    names = set()
    export_dir = getattr(pe, "DIRECTORY_ENTRY_EXPORT", None)
    if export_dir is not None:
        for sym in export_dir.symbols:
            if sym.name:
                names.add(sym.name.decode("ascii", "replace"))
    return names


def imports(path: Path):
    pe = pefile.PE(str(path))
    result = []
    for entry in getattr(pe, "DIRECTORY_ENTRY_IMPORT", []):
        dll = entry.dll.decode("ascii", "replace").lower()
        funcs = [
            imp.name.decode("ascii", "replace") if imp.name else f"ord{imp.ordinal}"
            for imp in entry.imports
        ]
        result.append((dll, funcs))
    return result


def locate(dll: str) -> Path | None:
    for candidate in (
        BASE / dll,
        BASE / "PySide6" / dll,
        Path(r"C:\Windows\System32") / dll,
    ):
        if candidate.exists():
            return candidate
    return None


def main() -> int:
    for target in (BASE / "icuuc.dll", Path(r"C:\Windows\System32\icuuc.dll"), Path(r"C:\Windows\System32\icu.dll")):
        if not target.exists():
            continue
        vi = target.VersionInfo if hasattr(target, "VersionInfo") else None
        pe = pefile.PE(str(target), fast_load=True)
        pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_EXPORT"]])
        ed = getattr(pe, "DIRECTORY_ENTRY_EXPORT", None)
        syms = [s.name.decode() for s in ed.symbols if s.name] if ed else []
        print(f"{target} n={len(syms)}")
        print("  sample:", syms[:12])
    print("== imports of Qt6Core for icuuc ==")
    for dll, funcs in imports(QT):
        exp = exports(locate(dll)) if locate(dll) else None
        if exp is None:
            print(f"MISSING DLL {dll}")
            continue
        missing = [f for f in funcs if f not in exp]
        if missing:
            print(f"{dll}: MISSING {len(missing)} of {len(funcs)}")
            for name in missing[:40]:
                print("   ", name)
        else:
            print(f"{dll}: OK ({len(funcs)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
