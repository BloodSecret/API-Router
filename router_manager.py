from __future__ import annotations

import getpass
import json
import os
import secrets
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import keyring

ROOT = Path(__file__).resolve().parent
ROUTES_FILE = ROOT / "routes.json"
SETTINGS_FILE = ROOT / "settings.json"
CONFIG_FILE = ROOT / "config.yaml"
SERVICE_NAME = "SelfCharm-LiteLLM"
MASTER_ACCOUNT = "__LITELLM_MASTER_KEY__"
MODEL_ALIAS = "unified"

PROVIDERS = {
    "1": ("OpenAI", "openai"),
    "2": ("Anthropic", "anthropic"),
    "3": ("Google Gemini", "gemini"),
    "4": ("OpenRouter", "openrouter"),
    "5": ("DeepSeek", "deepseek"),
    "6": ("Mistral", "mistral"),
    "7": ("Groq", "groq"),
    "8": ("Together AI", "together_ai"),
    "9": ("Другой OpenAI-compatible", "openai"),
}


def load_routes() -> list[dict]:
    if not ROUTES_FILE.exists():
        return []
    try:
        data = json.loads(ROUTES_FILE.read_text(encoding="utf-8"))
        if not isinstance(data, list):
            raise ValueError("routes.json должен содержать список.")
        return data
    except Exception as exc:
        raise RuntimeError(f"Не удалось прочитать {ROUTES_FILE}: {exc}") from exc


def yaml_quote(value: str) -> str:
    # JSON-строки являются корректными строковыми значениями YAML.
    return json.dumps(value, ensure_ascii=False)


def load_settings() -> dict:
    if not SETTINGS_FILE.exists():
        return {"host": "127.0.0.1", "port": 4000}
    try:
        data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        host = str(data.get("host", "127.0.0.1") or "127.0.0.1").strip()
        try:
            port = int(data.get("port", 4000))
        except (TypeError, ValueError):
            port = 4000
        if not (1 <= port <= 65535):
            port = 4000
        strategy = str(data.get("routing_strategy", "simple-shuffle") or "simple-shuffle")
        try:
            retries = max(0, min(10, int(data.get("num_retries", 2))))
        except (TypeError, ValueError):
            retries = 2
        return {
            "host": host,
            "port": port,
            "routing_strategy": strategy,
            "num_retries": retries,
        }
    except Exception as exc:
        print(f"[warn] Не удалось прочитать settings.json: {exc}. Используются значения по умолчанию.")
        return {
            "host": "127.0.0.1",
            "port": 4000,
            "routing_strategy": "simple-shuffle",
            "num_retries": 2,
        }


def find_litellm_executable(settings: dict) -> str | None:
    executable = shutil.which("litellm")
    if executable:
        return executable
    suffix = ".exe" if os.name == "nt" else ""
    candidates = [
        Path(sys.executable).resolve().parent / f"litellm{suffix}",
        Path(sys.executable).resolve().parent / "Scripts" / f"litellm{suffix}",
    ]
    if getattr(sys, "frozen", False):
        base = Path(sys.executable).resolve().parent
        for directory in (base, base.parent / "SelfCharmRouterProxy", base.parent):
            candidate = directory / "SelfCharmRouterProxy.exe"
            if candidate.exists():
                candidates.insert(0, candidate)
    for candidate in candidates:
        if candidate.exists():
            return str(candidate)
    print("Команда LiteLLM не найдена в активном Python-окружении.")
    print("В активированном .venv выполни: python -m pip install 'litellm[proxy]'")
    return None


def write_config(routes: list[dict]) -> None:
    settings = load_settings()
    if not routes:
        CONFIG_FILE.write_text(
            "# Пока нет подключённых моделей. Добавь хотя бы один ключ через router_manager.py\n"
            "model_list: []\n",
            encoding="utf-8",
        )
        ROUTES_FILE.write_text("[]\n", encoding="utf-8")
        return

    lines = ["model_list:"]
    for item in routes:
        lines.extend([
            f"  - model_name: {MODEL_ALIAS}",
            "    litellm_params:",
            f"      model: {yaml_quote(item['litellm_model'])}",
            f"      api_key: {yaml_quote('os.environ/' + item['env_name'])}",
        ])
        if item.get("api_base"):
            lines.append(f"      api_base: {yaml_quote(item['api_base'])}")

    lines.extend([
        "",
        "router_settings:",
        f'  routing_strategy: {json.dumps(str(settings.get("routing_strategy", "simple-shuffle")))}',
        f'  num_retries: {int(settings.get("num_retries", 2))}',
        "",
        "general_settings:",
        '  master_key: "os.environ/LITELLM_MASTER_KEY"',
        "",
    ])

    # Сохраняем резервную копию пользовательского config.yaml перед заменой.
    if CONFIG_FILE.exists():
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup = ROOT / f"config.yaml.backup-{stamp}"
        shutil.copy2(CONFIG_FILE, backup)
        print(f"[backup] Старый config.yaml сохранён: {backup.name}")

    CONFIG_FILE.write_text("\n".join(lines), encoding="utf-8")
    ROUTES_FILE.write_text(
        json.dumps(routes, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def ensure_master_key() -> str:
    value = keyring.get_password(SERVICE_NAME, MASTER_ACCOUNT)
    if not value:
        value = "sk-" + secrets.token_urlsafe(40)
        keyring.set_password(SERVICE_NAME, MASTER_ACCOUNT, value)
        print("[security] Создан локальный ключ доступа к LiteLLM и сохранён в Windows Credential Manager.")
    return value


def add_route() -> None:
    print("\nПровайдер:")
    for number, (name, _) in PROVIDERS.items():
        print(f"  {number}. {name}")

    choice = input("Номер провайдера: ").strip()
    if choice not in PROVIDERS:
        print("Неизвестный вариант.")
        return

    provider_name, prefix = PROVIDERS[choice]
    model_id = input("ID модели у провайдера (пример: gpt-4o, claude-..., gemini-...): ").strip()
    if not model_id:
        print("ID модели не может быть пустым.")
        return

    # Если пользователь случайно ввёл префикс LiteLLM, не дублируем его.
    if model_id.startswith(prefix + "/"):
        litellm_model = model_id
    else:
        litellm_model = f"{prefix}/{model_id}"

    api_base = ""
    if choice == "9":
        api_base = input("Base URL API (например, https://host.example/v1): ").strip()
        if not api_base:
            print("Для OpenAI-compatible провайдера нужен Base URL.")
            return

    api_key = getpass.getpass("API key (ввод скрыт): ").strip()
    if not api_key:
        print("Пустой ключ — отмена.")
        return

    routes = load_routes()
    env_name = f"ROUTE_KEY_{len(routes) + 1:04d}"

    # Не перезаписываем существующий секрет при удалении/перестановке записей.
    used = {item["env_name"] for item in routes}
    index = 1
    while env_name in used:
        index += 1
        env_name = f"ROUTE_KEY_{len(routes) + index:04d}"

    try:
        keyring.set_password(SERVICE_NAME, env_name, api_key)
    except Exception as exc:
        print(f"Не удалось сохранить ключ в Windows Credential Manager: {exc}")
        print("Ключ не был записан в config.yaml или routes.json.")
        return

    routes.append({
        "provider": provider_name,
        "litellm_model": litellm_model,
        "api_base": api_base,
        "env_name": env_name,
    })
    write_config(routes)
    ensure_master_key()
    print(f"Добавлено: {provider_name} / {litellm_model}")
    print(f"Всего подключений: {len(routes)}")
    print("Сам API-ключ хранится в Windows Credential Manager, а не в YAML/JSON.")


def list_routes() -> None:
    routes = load_routes()
    if not routes:
        print("\nПодключений пока нет.")
        return
    print("\nПодключения:")
    for i, item in enumerate(routes, 1):
        extra = f" | Base URL: {item['api_base']}" if item.get("api_base") else ""
        print(f"  {i}. {item['provider']} | {item['litellm_model']}{extra}")
    print(f"Всего: {len(routes)}")


def remove_route() -> None:
    routes = load_routes()
    list_routes()
    if not routes:
        return
    raw = input("Номер подключения для удаления: ").strip()
    if not raw.isdigit() or not (1 <= int(raw) <= len(routes)):
        print("Неверный номер.")
        return
    item = routes.pop(int(raw) - 1)
    try:
        keyring.delete_password(SERVICE_NAME, item["env_name"])
    except keyring.errors.PasswordDeleteError:
        pass
    write_config(routes)
    print(f"Удалено подключение: {item['provider']} / {item['litellm_model']}")


def show_client_key() -> None:
    value = keyring.get_password(SERVICE_NAME, MASTER_ACCOUNT)
    if not value:
        value = ensure_master_key()
    print("\\nAPI key для OpenCodex (хранится в Windows Credential Manager):")
    print(value)


def start_router() -> None:
    routes = load_routes()
    if not routes:
        print("Сначала добавь хотя бы один API-ключ.")
        return

    settings = load_settings()
    executable = find_litellm_executable(settings)
    if not executable:
        return

    env = os.environ.copy()
    missing = []
    for item in routes:
        value = keyring.get_password(SERVICE_NAME, item["env_name"])
        if not value:
            missing.append(item["env_name"])
        else:
            env[item["env_name"]] = value

    if missing:
        print("Не найдены секреты в Windows Credential Manager: " + ", ".join(missing))
        print("Удалите отсутствующие записи и добавьте ключи заново.")
        return

    env["LITELLM_MASTER_KEY"] = ensure_master_key()

    print(f"\nЗапускаю LiteLLM на http://{settings['host']}:{settings['port']}")
    print("Модель для клиента: unified")
    print("Остановка: Ctrl+C\n")
    try:
        subprocess.run(
            [
                executable,
                "--config",
                str(CONFIG_FILE),
                "--host",
                settings["host"],
                "--port",
                str(settings["port"]),
            ],
            cwd=str(ROOT),
            env=env,
            check=False,
        )
    except KeyboardInterrupt:
        print("\nLiteLLM остановлен.")


def main() -> None:
    if os.name != "nt":
        print("Этот менеджер рассчитан на Windows 11 и Windows Credential Manager.")
        raise SystemExit(1)

    try:
        backend = keyring.get_keyring()
        print(f"Хранилище секретов: {backend.__class__.__name__}")
        if getattr(backend, "priority", 0) <= 0:
            raise RuntimeError("Не найден безопасный backend keyring для Windows.")
    except Exception as exc:
        print(f"Ошибка инициализации хранилища ключей: {exc}")
        print("Установи keyring в активном виртуальном окружении: python -m pip install keyring")
        raise SystemExit(1)

    while True:
        print("\n========== SELFCHARM API ROUTER ==========")
        print("1. Добавить API-ключ")
        print("2. Показать подключения")
        print("3. Удалить подключение")
        print("4. Пересобрать config.yaml")
        print("5. Запустить LiteLLM")
        print("6. Показать API key для OpenCodex")
        print("7. Запустить графический интерфейс (GUI)")
        print("0. Выход")
        choice = input("Выбор: ").strip()

        try:
            if choice == "1":
                add_route()
            elif choice == "2":
                list_routes()
            elif choice == "3":
                remove_route()
            elif choice == "4":
                write_config(load_routes())
                print("config.yaml пересобран.")
            elif choice == "5":
                start_router()
            elif choice == "6":
                show_client_key()
            elif choice == "7":
                launch_gui()
            elif choice == "0":
                break
            else:
                print("Выбери пункт от 0 до 7.")
        except (KeyboardInterrupt, EOFError):
            print("\nВыход.")
            break
        except Exception as exc:
            print(f"Ошибка: {exc}")


def launch_gui() -> None:
    """Запуск desktop-приложения из консольного режима."""
    try:
        from app.main import main as gui_main
    except Exception as exc:
        print(f"Не удалось загрузить GUI: {exc}")
        print("Установи PySide6: python -m pip install PySide6")
        return
    raise SystemExit(gui_main())


if __name__ == "__main__":
    main()
