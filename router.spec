# -*- mode: python ; coding: utf-8 -*-
"""Сборка desktop-приложения в один .exe (PyInstaller)."""

from __future__ import annotations

from pathlib import Path

from PyInstaller.utils.hooks import (
    collect_data_files,
    collect_dynamic_libs,
    collect_submodules,
)

import os

ROOT = Path(os.getcwd())
APP_ICON = ROOT / "иконка" / "API Router.ico"
if not APP_ICON.is_file():
    raise FileNotFoundError(f"Не найден значок приложения: {APP_ICON}")

datas = collect_data_files("litellm")
datas += collect_data_files("keyring")
datas += collect_data_files("azure.identity")
datas += [(str(APP_ICON), "assets")]
hiddenimports = [
    "litellm",
    "litellm.proxy.proxy_server",
    "litellm.proxy.proxy_cli",
    "litellm.proxy.proxy_cli",
    "uvicorn.logging",
    "uvicorn.loops.auto",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan.on",
    "litellm.llms.custom_httpx.anthropic",
    "keyring.backends.Windows",
    "win32ctypes.pywintypes",
]
hiddenimports += collect_submodules("litellm.proxy")
hiddenimports += collect_submodules("azure.identity")
hiddenimports += collect_submodules("azure.core")
hiddenimports += collect_submodules("msal")
hiddenimports += collect_submodules("llama_cpp")
hiddenimports += [
    "keyring.backends",
    "keyring.backends.Windows",
    "keyring.backends.fail",
    "keyring.backends.chainer",
    "keyring.core",
    "keyring.core.get_password",
    "keyring.core.set_password",
    "keyring.core.delete_password",
    "keyring.core.get_credential",
    "keyring.backend",
    "win32ctypes.pywintypes",
]

# shiboken6.abi3.dll обязана лежать рядом с pyside6.abi3.dll (в папке PySide6),
# иначе Windows не находит её и QtCore падает с "не найдена указанная процедура".
qt_binaries = []
qt_binaries += collect_dynamic_libs("llama_cpp")
for _entry in collect_dynamic_libs("shiboken6"):
    _src, _dest_dir = _entry[0], _entry[1]
    name = os.path.basename(_src)
    if name.lower() == "shiboken6.abi3.dll":
        # Должна лежать рядом с pyside6.abi3.dll, иначе QtCore не грузится.
        qt_binaries.append((_src, "PySide6"))
    else:
        qt_binaries.append((_src, _dest_dir))

a = Analysis(
    ["app/main.py"],
    pathex=[str(ROOT)],
    binaries=qt_binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "notebook", "IPython"],
    noarchive=False,
)

# --- Принудительное использование VC++ runtime из PySide6 ---
# Python 3.10.5 несёт VCRUNTIME140 14.29, а Qt 6.12 из PySide6 6.12 собран
# под 14.44+. Если в корне _internal остаётся старый vcruntime, Windows
# переиспользует уже загруженную DLL и QtCore падает с
# "DLL load failed while importing QtCore: Не найдена указанная процедура".
import importlib.util as _ilu

_pyside_pkg = Path(_ilu.find_spec("PySide6").submodule_search_locations[0])
_VC_RUNTIME_NAMES = (
    "VCRUNTIME140.dll",
    "VCRUNTIME140_1.dll",
    "MSVCP140.dll",
    "MSVCP140_1.dll",
    "MSVCP140_2.dll",
    "CONCRT140.dll",
)


def _override_root_vc_runtime(toc):
    replaceable = {
        name.lower() for name in _VC_RUNTIME_NAMES if (_pyside_pkg / name).exists()
    }
    fresh = []
    for entry in toc:
        dest_path = Path(str(entry[0]))
        if dest_path.parent == Path(".") and dest_path.name.lower() in replaceable:
            continue
        fresh.append(entry)
    for name in _VC_RUNTIME_NAMES:
        src = _pyside_pkg / name
        if src.exists():
            fresh.append((name, str(src), "BINARY"))
    return fresh


a.binaries = _override_root_vc_runtime(a.binaries)


# --- Не тащить сторонний ICU из PATH ---
# Qt6Core.dll из PySide6 импортирует unversioned `icuuc.dll` и рассчитан на
# системный ICU Windows 10+ (System32\icuuc.dll -> icu.dll). Если в PATH
# найден ICU из MSYS2/poppler/Git, PyInstaller копирует его в _internal,
# он затеняет системный и QtCore падает с "Не найдена указанная процедура"
# (в таком ICU символы экспортируются как ucnv_open_78 / C++ mangled).
def _drop_foreign_icu(toc):
    return [
        entry
        for entry in toc
        if not (
            Path(str(entry[0])).name.lower() in {"icuuc.dll", "icuin.dll"}
            or Path(str(entry[0])).name.lower().startswith("icudt")
            and Path(str(entry[0])).name.lower().endswith(".dll")
        )
    ]


a.binaries = _drop_foreign_icu(a.binaries)
a.datas = _drop_foreign_icu(a.datas)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    name="SelfCharmRouter",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(APP_ICON),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="SelfCharmRouter",
)

# --- Консольный исполняемый файл LiteLLM Proxy ---
# GUI-приложение запускает его как дочерний процесс и читает stdout.
proxy_a = Analysis(
    ["app/proxy_entry.py"],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "notebook", "IPython", "PySide6"],
    noarchive=False,
)
proxy_pyz = PYZ(proxy_a.pure)
proxy_exe = EXE(
    proxy_pyz,
    proxy_a.scripts,
    [],
    name="SelfCharmRouterProxy",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

proxy_coll = COLLECT(
    proxy_exe,
    proxy_a.binaries,
    proxy_a.datas,
    strip=False,
    upx=False,
    name="SelfCharmRouterProxy",
)
