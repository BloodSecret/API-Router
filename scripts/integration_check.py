"""Ручная интеграционная проверка: старт/стоп LiteLLM и работа с подключениями.

Запуск: python scripts/integration_check.py
"""

from __future__ import annotations

import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.core.controller import RouterController  # noqa: E402
from app.core.server import ServerState, find_litellm_executable  # noqa: E402

FAILURES: list[str] = []


def check(condition: bool, message: str) -> None:
    status = "OK  " if condition else "FAIL"
    print(f"[{status}] {message}")
    if not condition:
        FAILURES.append(message)


def main() -> int:
    print("=== Проверка окружения ===")
    executable = find_litellm_executable()
    check(bool(executable), f"Исполняемый файл LiteLLM найден: {executable}")
    if not executable:
        return 1

    workdir = Path(tempfile.mkdtemp(prefix="router-check-"))
    controller = RouterController(workdir)

    print("\n=== Хранилище секретов ===")
    try:
        backend = controller.secrets.verify_backend()
        check(True, f"Backend keyring: {backend}")
    except Exception as exc:
        check(False, f"Ошибка keyring: {exc}")
        return 1

    print("\n=== Добавление подключения ===")
    item = controller.add_route("openai", "gpt-4o", "sk-test-dummy-key-0001")
    check(item.env_name.startswith("ROUTE_KEY_"), f"Создано подключение {item.env_name}")
    check(
        controller.secrets.get_api_key(item.env_name) == "sk-test-dummy-key-0001",
        "Ключ сохранён в Windows Credential Manager",
    )
    config_text = (workdir / "config.yaml").read_text(encoding="utf-8")
    check("sk-test-dummy-key-0001" not in config_text, "Ключ не попал в config.yaml")
    check("sk-test-dummy-key-0001" not in (workdir / "routes.json").read_text(encoding="utf-8"),
          "Ключ не попал в routes.json")

    print("\n=== Проверка несовместимости моделей ===")
    try:
        controller.add_route("openai", "text-embedding-3-small", "sk-test-dummy-key-0002")
        check(False, "Несовместимая модель принята в ту же группу (ошибка)")
    except Exception as exc:
        check("несовместим" in str(exc).lower(), f"Несовместимость отклонена: {exc}")

    print("\n=== Запуск LiteLLM ===")
    try:
        controller.start_server()
    except Exception as exc:
        check(False, f"Не удалось запустить LiteLLM: {exc}")
        shutil.rmtree(workdir, ignore_errors=True)
        return 1

    started = False
    for _ in range(60):
        if controller.server.state == ServerState.RUNNING:
            started = True
            break
        if controller.server.state == ServerState.ERROR:
            break
        time.sleep(0.5)

    check(started, f"Сервер перешёл в состояние «{controller.server.state}»")
    check(controller.server.pid is not None, f"PID процесса: {controller.server.pid}")

    if started:
        settings = controller.load_settings()
        address = controller.server.api_address(settings)
        ok, message = controller.server.check_health(settings)
        check(ok, f"Health-check {address}: {message}")

    print("\n=== Остановка LiteLLM ===")
    pid = controller.server.pid
    controller.stop_server()
    check(controller.server.state == ServerState.STOPPED, "Сервер остановлен")
    time.sleep(1.0)
    if pid:
        still_alive = any(
            proc.is_running() and proc.pid == pid for proc in _psutil_processes()
        )
        check(not still_alive, "Процесс LiteLLM действительно завершён")

    print("\n=== Удаление подключения ===")
    controller.remove_route(item.env_name)
    check(controller.list_routes() == [], "Подключение удалено из routes.json")
    check(
        controller.secrets.get_api_key(item.env_name) is None,
        "Секрет удалён из Windows Credential Manager",
    )
    check(
        "model_list: []" in (workdir / "config.yaml").read_text(encoding="utf-8"),
        "config.yaml очищен",
    )

    print("\n=== Бэкапы ===")
    backups = controller.storage.list_backups()
    check(bool(backups), f"Резервные копии созданы: {len(backups)} шт.")

    shutil.rmtree(workdir, ignore_errors=True)

    print()
    if FAILURES:
        print(f"ПРОВАЛЕНО проверок: {len(FAILURES)}")
        for item in FAILURES:
            print(f"  - {item}")
        return 1
    print("Все проверки пройдены.")
    return 0


def _psutil_processes():
    try:
        import psutil
    except ImportError:
        return []
    return psutil.process_iter()


if __name__ == "__main__":
    raise SystemExit(main())

