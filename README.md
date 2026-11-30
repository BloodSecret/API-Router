# SelfCharm API Router - Desktop (PySide6)

Локальный API-роутер поверх LiteLLM Proxy с графическим интерфейсом на Windows 11.

## Возможности

| Раздел | Что делает |
|---|---|
| **Dashboard** | Статус процесса LiteLLM, Start / Stop / Restart, PID, uptime, адрес API, master key |
| **Providers** | Добавление, редактирование, проверка и удаление API-ключей, пересборка `config.yaml` |
| **Models** | Список моделей, алиасы, дерево групп маршрутизации с указанием типа модели |
| **Routing** | Автоматическая балансировка, ручной выбор подключения, отключение отдельных подключений |
| **Logs** | Журнал сервера, ошибки, состояние подключений, история запросов, фильтр и экспорт |
| **Settings** | Host, порт, число повторов, автозапуск, master key, резервные копии |

## Безопасность

- API-ключи провайдеров и master key хранятся **только** в Windows Credential Manager
  (`keyring` -> `WinVaultKeyring`, service `SelfCharm-LiteLLM`).
- В `config.yaml` / `routes.json` / логах секретов нет - только ссылки вида
  `api_key: "os.environ/ROUTE_KEY_0001"` и `master_key: "os.environ/LITELLM_MASTER_KEY"`.
- Вывод процесса LiteLLM проходит через фильтр `redact_secrets` - значения ключей
  вырезаются из журнала.
- Перед каждой перезаписью `config.yaml`, `routes.json` и `settings.json` создаётся
  резервная копия в папке `backups/` (хранятся последние 25 копий каждого файла).

## Структура проекта

```
app/
  main.py              # точка входа GUI
  core/
    models.py          # RouteItem, RouterSettings, определение типа модели
    secrets.py         # обёртка над Windows Credential Manager
    storage.py         # routes.json / settings.json / config.yaml + бэкапы
    server.py          # управление процессом LiteLLM в отдельном потоке
    validator.py       # проверка API-ключа реальным запросом к провайдеру
    controller.py      # бизнес-логика без Qt
    bus.py             # заглушка шины сигналов для консольного режима
  ui/
    theme.py           # тёмная тема Fusion
    main_window.py     # боковая навигация и стек страниц
    bus.py             # шина сигналов Qt
    workers.py         # фоновые задачи через QThreadPool
    pages/             # dashboard, providers, models, routing, logs, settings
router_manager.py     # консольный режим (сохранён) + пункт запуска GUI
scripts/
  integration_check.py # сквозная проверка: ключи, запуск/остановка LiteLLM, удаление
tests/                 # pytest: контроллер, модели, секреты, GUI
router.spec            # PyInstaller-спецификация
build_exe.bat          # сборка .exe
```

## Запуск

```bat
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python app\main.py
```

Консольный режим (старая функциональность сохранена):

```bat
.venv\Scripts\python router_manager.py
```

## Сборка .exe

```bat
build_exe.bat
```

Результат: `dist\SelfCharmRouter\SelfCharmRouter.exe`. Рабочая папка приложения -
рядом с exe, там создаются `routes.json`, `settings.json`, `config.yaml` и `backups\`.

## Тесты

```bat
.venv\Scripts\python -m pytest -q
.venv\Scripts\python scripts\integration_check.py
```

## Группы маршрутизации и совместимость моделей

Тип модели определяется автоматически (`chat`, `embedding`, `image`, `audio`).
В один алиас нельзя добавить модели разных типов - приложение отклонит добавление
с понятным сообщением. Для разных типов используйте разные алиасы.

## Замечание про кодировку

LiteLLM печатает баннер в stdout. На русской локали Windows это падало с
`UnicodeEncodeError: 'charmap' codec can't encode characters`. Поэтому в окружение
дочернего процесса выставляется `PYTHONIOENCODING=utf-8` и `PYTHONUTF8=1`.

