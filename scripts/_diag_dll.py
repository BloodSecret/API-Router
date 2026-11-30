import ctypes
import os
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

base = r"C:\AI-Router\dist\SelfCharmRouter\_internal\PySide6"
os.add_dll_directory(base)
os.add_dll_directory(r"C:\AI-Router\dist\SelfCharmRouter\_internal")

try:
    dll = ctypes.CDLL(os.path.join(base, "Qt6Core.dll"))
    dll.qVersion.restype = ctypes.c_char_p
    print("Qt6Core OK:", dll.qVersion())
except OSError as exc:
    print("Qt6Core FAIL:", exc)

try:
    sh = ctypes.CDLL(os.path.join(base, "shiboken6.abi3.dll"))
    print("shiboken OK")
except OSError as exc:
    print("shiboken FAIL:", exc)

try:
    ps = ctypes.CDLL(os.path.join(base, "pyside6.abi3.dll"))
    print("pyside6 OK")
except OSError as exc:
    print("pyside6 FAIL:", exc)

