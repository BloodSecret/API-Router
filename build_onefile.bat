@echo off
setlocal
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
if not exist ".venv\Scripts\python.exe" exit /b 1
.venv\Scripts\python.exe scripts\verify_local_llama_wheel.py || exit /b 1
.venv\Scripts\python.exe -m pip install -r requirements.txt || exit /b 1
.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean router_onefile.spec || exit /b 1
endlocal
