# PyInstaller one-file build. LiteLLM is launched as this same executable with
# --proxy-child and therefore remains a separate OS process.
from __future__ import annotations

import importlib.util
import os
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

ROOT = Path(os.getcwd())
APP_ICON = ROOT / "иконка" / "API Router.ico"
if not APP_ICON.is_file():
    raise FileNotFoundError(f"Не найден значок приложения: {APP_ICON}")
datas = collect_data_files("litellm") + collect_data_files("keyring")
datas += collect_data_files("azure.identity")
datas += [(str(APP_ICON), "assets")]
datas += [
    (str(path), str(Path("app") / "web" / path.relative_to(ROOT / "app" / "web").parent))
    for path in (ROOT / "app" / "web").rglob("*") if path.is_file()
]
hiddenimports = [
    "litellm",
    "litellm.proxy.proxy_cli",
    "litellm.proxy.proxy_server",
    "app.proxy_callbacks",
    "app.proxy_entry",
    "keyring.backends.Windows",
    "keyring.backends",
    "keyring.backends.fail",
    "keyring.backends.chainer",
    "keyring.core",
    "win32ctypes.pywintypes",
    "uvicorn.logging",
    "uvicorn.loops.auto",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan.on",
]
hiddenimports += collect_submodules("litellm.proxy")
hiddenimports += collect_submodules("azure.identity")
hiddenimports += collect_submodules("azure.core")
hiddenimports += collect_submodules("msal")
hiddenimports += collect_submodules("llama_cpp")
binaries = collect_dynamic_libs("llama_cpp")

qt_binaries = []
for source, destination in collect_dynamic_libs("shiboken6"):
    if os.path.basename(source).lower() == "shiboken6.abi3.dll":
        qt_binaries.append((source, "PySide6"))
    else:
        qt_binaries.append((source, destination))

a = Analysis(
    ["app/main.py"],
    pathex=[str(ROOT)],
    binaries=qt_binaries + binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "notebook", "IPython"],
    noarchive=False,
)

import importlib.util as _ilu
_pyside_spec = _ilu.find_spec("PySide6")
_pyside_pkg = Path(next(iter(_pyside_spec.submodule_search_locations)))
_vc_names = ("VCRUNTIME140.dll", "VCRUNTIME140_1.dll", "MSVCP140.dll",
             "MSVCP140_1.dll", "MSVCP140_2.dll", "CONCRT140.dll")
_replaceable = {name.lower() for name in _vc_names if (_pyside_pkg / name).exists()}
a.binaries = [entry for entry in a.binaries
              if not (Path(str(entry[0])).parent == Path(".")
                      and Path(str(entry[0])).name.lower() in _replaceable)]
for name in _vc_names:
    source = _pyside_pkg / name
    if source.exists():
        a.binaries.append((name, str(source), "BINARY"))
a.binaries = [
    entry for entry in a.binaries
    if not (Path(str(entry[0])).name.lower() in {"icuuc.dll", "icuin.dll"}
            or (Path(str(entry[0])).name.lower().startswith("icudt")
                and Path(str(entry[0])).name.lower().endswith(".dll")))
]
a.datas = [
    entry for entry in a.datas
    if not (Path(str(entry[0])).name.lower() in {"icuuc.dll", "icuin.dll"}
            or (Path(str(entry[0])).name.lower().startswith("icudt")
                and Path(str(entry[0])).name.lower().endswith(".dll")))
]

pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="APIRouter",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    icon=str(APP_ICON),
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
