@echo off
REM Сборка .exe одной папки (--onedir) и проверка результата.
setlocal
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8

if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] Не найден .venv\Scripts\python.exe
    exit /b 1
)

echo [1/3] Установка зависимостей...
.venv\Scripts\python.exe scripts\verify_local_llama_wheel.py || exit /b 1
.venv\Scripts\python.exe -m pip install -r requirements.txt || exit /b 1

echo [2/3] Сборка SelfCharmRouter.exe...
.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean router.spec || exit /b 1

echo [3/3] Готово: dist\SelfCharmRouter\SelfCharmRouter.exe
echo.
echo ВНИМАНИЕ: запускать exe нужно из папки dist\SelfCharmRouter\
echo (рядом с ним лежат библиотеки Qt и данные litellm).
endlocal
