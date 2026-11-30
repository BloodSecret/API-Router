# Router Agent and Model Ratings Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

> **Состояние на 2026-11-28:** сверять текущий код до дальнейшей реализации. Несколько изменений могли появиться после предыдущей фиксации. Статус отражает проверяемые исходники и тесты, а не обещание выпуска.

**Цель:** развивать существующий API Router: агент управления на выбранной модели Router и evidence-based рейтинг моделей без тестовых вызовов к моделям.

**Архитектура:** использовать существующий `RouterController` и `ModelRegistry` в активной SQLite, публичные benchmark feeds через отдельный refresh service, вычисление score из локальных evidence и ограниченный tool agent через loopback LiteLLM Proxy. Существующие PySide6/WebEngine/WebChannel и отдельный процесс Proxy сохраняются.

**Стек:** Python 3.10+, PySide6, SQLite, QWebChannel, LiteLLM Proxy, keyring/Windows Credential Manager, pytest, PyInstaller.

**Спецификация:** `docs/superpowers/specs/2026-11-27-router-agent-and-model-ratings-design.md`

## Общие ограничения

- Единственная рабочая БД: `RouterController.get_registry()` → `self.root / "database" / "router.db"`; не создавать параллельное хранилище рейтинга.
- Схема `ModelRegistry.SCHEMA_VERSION = 10`, additive migration и backup `.pre-migration-*.bak`.
- Все обнаруженные модели остаются видны без оценки; score отсутствует как `None`, а не ноль.
- Benchmark refresh — только allowlisted HTTPS GET; никаких chat/completion вызовов для измерения качества.
- Секреты остаются в keyring; никакие секреты не выдаются JS/LLM context/SQLite/обычным логам.
- Agent tools — только типизированные Router-действия; никаких shell, произвольного Python, файлового доступа или произвольной навигации.
- Долгие операции выполняются вне GUI-потока; LiteLLM Proxy остаётся отдельным процессом.

## Review Focus

1. Полнота coverage и отсутствие выдуманных benchmark результатов — математика и формулы должны быть согласованы, тесты в `tests/test_rating_math.py`.
2. Конкурентные изменения/неполные ответы источника не должны заменять свежий cache — `tests/test_rating_refresh.py`.
3. Новая модель либо новое имя в benchmark cohort не должно менять score только случайно/из-за неуверенного mapping — `tests/test_rating_catalog.py`.
4. Секреты не должны уходить в prompt/tool/result/log — `tests/test_router_agent.py`, `tests/test_rating_registry.py`.
5. Состояние UI/окна при live refresh должно быть проверено на реальном Windows запуске, не только статическими GUI assertions — `tests/test_router_agent_gui.py`, `tests/test_window_chrome.py` плюс пока незапущенный desktop smoke test.

## File Map

- `app/core/registry.py` — существующая SQLite схема, миграции, CRUD/история.
- `app/core/controller.py` — текущая точка открытия Registry и бизнес-операции Router.
- `app/core/ratings/sources.py` — descriptors, allowlist и parsers.
- `app/core/ratings/service.py` — HTTP GET/cache/refresh orchestration.
- `app/core/ratings/scoring.py`, `app/core/ratings/catalog.py` — score mathematics, evidence mapping, snapshots.
- `app/core/agent/router_agent.py` — prompt, tool schemas, orchestration и verification.
- `app/ui/web_bridge.py`, `app/web/app.js`, `app/web/style.css` — QWebChannel surface и GUI integration.
- `tests/test_rating_*.py`, `tests/test_router_agent*.py`, `tests/test_web_bridge.py`, `tests/test_window_chrome.py` — focused automated coverage.

---

## Сводный статус на 2026-11-28

| Этап | Состояние | Проверяемые факты |
|---|---|---|
| 1. SQLite Registry и миграция | Реализован | schema v10, old tables preserved, pre-migration backup; exact source Model IDs auto-merge; `model_identity_overrides` retains manual splits. |
| 2. Источники benchmark | Реализован для поддержанных feeds | Парсеры и статусы источников в `app/core/ratings/sources.py`; `tests/test_rating_sources.py` |
| 3. Рейтинг/математика | Реализовано по уточнённой формуле; тесты проходят | `scoring.py`/`catalog.py` используют каталог ожидаемых `source × characteristic`, consistent 70/30 aggregate, статус и предварительный score; `catalog-v2` |
| 4. Кэш и refresh | Реализован | `app/core/ratings/service.py`, bridge/background schedule; `tests/test_rating_refresh.py` |
| 5. Каталог моделей | Реализован основной поток | Registry snapshot и UI включают неоценённые модели, source IDs и ручные действия; `tests/test_rating_catalog.py`, UI contract tests |
| 6. Agent service/tools | Реализован ограниченный поток | `app/core/agent/router_agent.py`; allowlist включает `update_credential` и `update_source_model_id`; `tests/test_router_agent.py` |
| 7. Навигация и composer | Реализован основной поток | `app/web/app.js`, `app/web/style.css`, `app/ui/web_bridge.py`; GUI/window contract tests |
| 8. Release/EXE validation | Локальная сборка и smoke пройдены; чистая Windows VM не проверена | Полный suite 293 passed; compileall/node/pip check и PyInstaller build пройдены. Frozen GUI окно открылось в отдельном profile; Proxy child дал health 200; Desktop обновлён с backup и SHA-256 сверкой |

**Последний выполненный целевой прогон:**

```powershell
.\.venv\Scripts\python.exe -m pytest tests\test_rating_math.py tests\test_rating_sources.py tests\test_rating_refresh.py tests\test_rating_catalog.py tests\test_rating_migrations.py tests\test_rating_registry.py tests\test_rating_telemetry.py tests\test_router_agent.py tests\test_router_agent_gui.py tests\test_web_bridge.py tests\test_window_chrome.py -q
```

Результат раннего целевого прогона: **149 passed**. Финальный полный прогон 2026-11-28 после всех изменений: **293 passed**. `compileall`, `node --check app/web/app.js`, `pip check` и PyInstaller onefile build также завершились успешно. Изолированный frozen GUI startup показал окно и создал отдельную SQLite в smoke profile; сам Proxy child отдельно запущен, получил HTTP 200 на локальном health endpoint и остановлен. Desktop EXE заменён после backup; SHA-256 совпал с dist. Проверка на чистой Windows VM и интерактивная ручная проверка каждого UI действия не выполнены. Модельные API не вызывались.

---

### Этап 1: безопасно расширить существующий Registry — выполнен

**Файлы:** `app/core/registry.py`, `app/core/controller.py`; тесты `tests/test_rating_migrations.py`, `tests/test_rating_registry.py`, `tests/test_registry.py`.

- [x] `RouterController.get_registry()` остаётся единственным live entry point; DB путь `self.root/database/router.db`.
- [x] Схема v9 добавляет benchmark state/snapshots/observations, mappings, local notes, telemetry, rating history и predecessor relations; v10 добавляет `model_identity_overrides` для сохранения ручных разделений exact ID.
- [x] Перед migration существующей SQLite создаётся `.pre-migration-*.bak`; старые рейтинги сохраняются в legacy history, совместимые coding/reasoning — как local notes.
- [x] Тесты migration/registry входят в целевой прогон (**149 passed** суммарно для списка выше).

### Этап 2: публичные benchmark feeds — выполнен с ограниченным охватом

**Файлы:** `app/core/ratings/sources.py`; тест `tests/test_rating_sources.py`.

- [x] Парсеры для Arena HF dataset-server, SWE-bench JSON, Aider YAML, LiveBench judgment rows, LiveCodeBench official JSON, BFCL CSV.
- [x] Artificial Analysis отображается `needs_access`; Terminal-Bench — `unsupported`; запрещённый/ненадёжный HTML scrape не добавлен.
- [x] Парсеры сохраняют metric/unit/track/release/harness/date/provenance насколько исходный feed их предоставляет.
- [x] Fixture parser tests прошли в целевом прогоне.
- [ ] Источники `needs_access`/`unsupported` не обеспечивают фактическое обновление данных; это известное ограничение, а не готовая интеграция.

### Этап 3: score, mapping и покрытия — реализовано по формуле дизайна

**Файлы:** `app/core/ratings/scoring.py`, `app/core/ratings/catalog.py`; тесты `tests/test_rating_math.py`, `tests/test_rating_catalog.py`.

- [x] Cohort separation по benchmark/release/track/metric/harness; `q` задан статически как authority × methodology × comparability.
- [x] Mid-rank percentiles, направление метрики, пропущенные данные, 70/30 и preliminary +1 реализованы и имеют тесты.
- [x] Exact ID mapping auto-confirmed; normalized-name mapping остаётся suggestion; unmapped публичные модели участвуют как benchmark-only ranking peers.
- [x] Coverage denominator построен из объявленных поддерживаемых source × characteristic и q; отображаемый процент учитывает отсутствие benchmark/mapping/сравнимого cohort, тесты math/catalog.
- [x] Зафиксирована согласованная двухуровневая 70/30 математика: общий `S` из `E`/`L`, trait `T_c` отдельно; UI объясняет их возможное несовпадение при неполных данных.
- [x] `full` требует оба агрегата, внешнее coverage 100%, локальное coverage 100% и заполнение всех пяти характеристик; иначе `partial`, null — `unrated`.
- [x] SQLite/Core сохраняет precision; UI показывает один знак, сортировка использует исходное значение.
- [x] Предшественник +1 проверяется через топологический порядок пересчёта; если родитель включён в тот же проход, используется только что вычисленный score. Добавлен regression test.

### Этап 4: cache-aware refresh и пересчёты — реализован, incremental boundary требует уточнения

**Файлы:** `app/core/ratings/service.py`, `app/ui/web_bridge.py`; тест `tests/test_rating_refresh.py`.

- [x] Условные GET с ETag/Last-Modified, source-specific due intervals, timeout, cancellation, pagination, сохранение предыдущего cache при ошибке/неполном feed.
- [x] Интервалы в текущем коде: 24 часа для Arena/SWE-bench/Aider/LiveBench/Artificial Analysis; 7 дней для LiveCodeBench/BFCL/Terminal-Bench.
- [x] Обычный scheduled refresh использует due-check, изменение fingerprint инициирует score recomputation.
- [x] При добавлении Router-модели вызывается пересчёт каталога; выбранный пересчёт сохраняет fingerprint/version/history.
- [ ] Расширить dependency recompute на все модели того же leaderboard cohort, включая влияние изменившегося unmapped peer на percentile; bridge сейчас ориентируется главным образом на confirmed mapping.
- [x] Повторный fingerprint идемпотентен через UNIQUE `(model_id, algorithm_version, input_fingerprint)` и `INSERT OR IGNORE`; повторная проверка полный набор.

### Этап 5: каталог всех моделей и корректировка связи — основной функционал реализован

**Файлы:** `app/core/registry.py`, `app/ui/web_bridge.py`, `app/web/app.js`, `app/web/style.css`; тесты `tests/test_rating_catalog.py`, `tests/test_router_agent_gui.py`, `tests/test_web_bridge.py`.

- [x] Registry snapshot включает все `list_models(include_inactive=True)`; UI не скрывает `rating=None` и располагает неопределённый score в конце.
- [x] UI показывает provider/source IDs, статус оценки и доступные benchmark suggestions; контекстное меню открывает detail/rating panel.
- [x] UI содержит ручное редактирование source Model ID, rename/alias, split/merge и ручную оценку.
- [x] Неуверенное benchmark-name mapping остаётся предложением, не влияет на score до подтверждения.
- [ ] Проверить полные provenance citations/raw-source drilldown и весь audit history в UI: snapshot сохраняет evidence, но интерфейс показывает только часть истории/сведений.
- [ ] Добавить визуальный end-to-end проход; существующие GUI тесты проверяют статические/event contracts.

### Этап 6: ограниченный агент — реализован; целевые agent tests прошли

**Файлы:** `app/core/agent/router_agent.py`, `app/ui/web_bridge.py`; тест `tests/test_router_agent.py`.

- [x] Bounded tool loop до 8 вызовов через выбранную модель loopback Proxy; readiness/startup, progress, cancellation, postcondition checks.
- [x] Инструменты включают управление provider/credential, discovery, rename/alias, merge/split, match suggestion, источниками и local numeric notes.
- [x] Добавлены `update_credential` (name/priority) и `update_source_model_id` (только заданный source); оба требуют прямого пользовательского запроса и проверки результата.
- [x] Native secure prompt/keyring, redaction, отсутствие долговременной chat history; неподтверждённые tools/reasoning/vision capability закрыты.
- [x] `tests/test_router_agent.py` прошёл отдельно (62 passed на focused run); финальный полный suite — 291 passed.
- [ ] Отдельный системный prompt сейчас Python-константа `SYSTEM_PROMPT`; версионируемого `instructions.md` как самостоятельного ресурса нет.
- [x] Native credential prompt отредактирован: показывает provider name и hostname, не URL path/query/userinfo; canary test проверяет отсутствие URL секретов.
- [ ] Провести полный независимый security review tool payloads/error paths; текущие security тесты проходят, но это не формальная внешняя сертификация.

### Этап 7: UI навигация, composer и оконные действия — реализовано на уровне contract tests

**Файлы:** `app/web/index.html`, `app/web/app.js`, `app/web/style.css`, `app/ui/web_bridge.py`, `app/ui/window_chrome.py`, `app/ui/web_window.py`; тесты `tests/test_router_agent_gui.py`, `tests/test_window_chrome.py`.

- [x] Основные вкладки: «Добавить модели», «Модели»; сохранены «Исключённые», «Журнал», «Настройки».
- [x] Composer: выбор модели, reasoning selector, image picker с Vision gate, auto-grow/scroll, cancel/progress.
- [x] Right-click model details, native window move/maximize wiring и icon/shortcut contract tests.
- [x] Agent GUI, bridge, window tests включены в полный прогон (**291 passed**).
- [ ] Визуально проверить фокус, layout/resizing, flicker, системные hit regions и actual fullscreen/maximize на пользовательском Windows Desktop.

### Этап 8: релизная проверка и Windows EXE — не выполнен в этом документальном проходе

**Файлы/артефакты:** `router_onefile.spec`, `router.spec`, build scripts, `dist/APIRouter.exe`, Desktop app folder. Только перед реальной поставкой проверять/менять Desktop; пользовательские data/keyring не трогать.

- [x] `compileall`, `node --check app/web/app.js`, `pip check`, полный `pytest -q` (**291 passed**).
- [x] PyInstaller onefile spec собран успешно; использованы PyInstaller 6.22.3 / Python 3.10.5, WebEngine hooks обнаружены. Команда: `python -m PyInstaller --noconfirm --clean router_onefile.spec`.
- [x] Frozen GUI запущен с изолированным `%LOCALAPPDATA%`; окно появилось и создало DB только в smoke profile. Замечание: onefile extraction занимает заметное время.
- [x] Frozen `--proxy-child` запущен отдельно с тестовым env-ref YAML, локальный health endpoint ответил 200; model API requests — 0; дочерний процесс и порт остановлены.
- [x] Desktop EXE обновлён после backup `APIRouter.exe.20261128-115452.pre-rating-agent.bak`; SHA-256 совпадает с dist.
- [ ] Проверить на чистой Windows VM, потому что среда разработки не является clean install.
- [ ] Подтвердить, что рабочая база и keyring credentials переживают обновление и перезапуск; не удалять/переносить пользовательские данные автоматически.

## Критерии закрытия

Этап считается закрытым только после обязательной проверки. Функциональные тесты, упаковка, локальный frozen UI startup, frozen Proxy health, Desktop replacement и hash-check выполнены. Остался чистый Windows VM/install check и ручной визуальный проход по UI; поэтому не заявляется полная сертификация доставки. Живые SQLite/keyring secrets не менялись.

## Продолжение работ: локальный помощник Qwen (2026-11-28)

- [x] Закрепить официальные llama.cpp b12833 CUDA 12.4 архивы и GGUF по revision/размеру/SHA-256; безопасная загрузка/распаковка уже реализована в `app/core/assistant/llama_distribution.py`.
- [x] Подключить отдельный loopback-only llama-server процесс, отмену, проверку startup-логов, контроль KV форматов и fallback контекста. Найден/исправлен корень прежнего отказа: backend обходил по внешнему циклу cache format, поэтому при неподтверждённом Q4_0 сбрасывал контекстные fallback; цикл переставлен, а чтение логов отвязано от lock процесса.
- [x] Реализовать `LocalRouterAssistant`, Qwen instructions и reuse ограниченного `RouterAgent` без LiteLLM Proxy для локального выполнения.
- [x] Реализовать точное auto-merge Model ID на backend; другие Model ID и разные версии остаются раздельными без прямой пользовательской просьбы.
- [x] Подключить команды `local_model_prepare`, `local_agent_run`, `local_agent_cancel`, состояние/прогресс и корректное завершение дочернего процесса.
- [x] Перенести ввод задачи в нативный Qt `QPlainTextEdit`; WebEngine/QWebChannel получает лишь действие без содержимого. Добавить canary regression tests.
- [x] Проверить fallback-порядок контекстов и фактический startup cache report unit tests; локальный Qwen реально запущен на данном ПК в CUDA/Q4_0/96K, synthetic completion получен.
- [x] Реально проверить tool вызов локального Qwen в отдельной временной SQLite: создан preset Google Gemini с проверенными adapter/protocol/Base URL; провайдерские API-запросы и ключи отсутствовали.
- [ ] Провести полный тестовый suite, `compileall`, `node --check`, `pip check`.
- [ ] Проверить реальный PyInstaller spec с локальным ассистентом, запустить EXE, замерить/исправить обнаруженные проблемы; сохранить данные при обновлении.
- [ ] После остановки приложения сохранить backup и обновить Desktop EXE; сравнить SHA-256.
- [ ] Не заявлять clean-install Windows VM проверку, пока не выполнена отдельная чистая система.

## Финальные результаты локального помощника и доставки (2026-11-28)

- [x] Полный pytest: **344 passed**; focused local/backend/UI: **40 passed**.
- [x] `compileall`, `node --check app/web/app.js`, `pip check` прошли.
- [x] PyInstaller onefile `dist/APIRouter.exe` собран, 391 702 786 bytes; SHA-256 `D148F19295AD7E891F0064CDC22D17779277874CD6E87D2A09A1E026A9512236`.
- [x] Новый frozen GUI открыл фактическое окно и штатно завершился с exit 0 на отдельном тестовом профиле.
- [x] Новый frozen Proxy child с отдельной synthetic test config ответил HTTP 200 на `/health/liveliness`; никаких реальных model/provider API calls.
- [x] Desktop EXE обновлён после backup, SHA-256 сверены.
- [ ] Проверить на чистой Windows VM — такой VM в окружении нет.
- [ ] Вручную подтвердить все GUI-переходы на чистой системе; текущие подтверждения включают реальный запуск основного окна, автотесты страниц и QWebChannel contracts.

**Примечание:** `--diagnose` в изолированной очищенной БД ожидаемо не запускает LiteLLM, пока не добавлено подключение. Отдельный frozen Proxy child health smoke проверяет именно упаковку и процессный запуск без обращения к поставщикам моделей.

## Provider API smoke и итог exact-ID merge (2026-11-28)

- [x] Добавлены 7 provider entries и 8 credentials, все секреты записаны только существующим Windows Credential Manager/keyring механизмом. Один опубликованный XPiki credential с истёкшей датой получил HTTP 401 и выключен; secret сохранён в keyring.
- [x] XPiki: GET каталога вернул 19 моделей; модель `claude-haiku-4-5` успешно ответила через Router, usage 6 tokens.
- [x] Codex Relay: GET каталога вернул 84 модели; `deepseek-v4.1-flash` и общий `claude-sonnet-5-5` успешно ответили через Router. У `claude-sonnet-5-5` источники XPiki+Relay маршрутизируются под одним логическим ID.
- [x] Выполнено 3 реальных коротких успешных completion-проверки; суммарно 255 reported tokens. Остальные API-проверки ограничены GET или некорректными model ID/доступом и помечены inactive без удаления keyring entries.
- [x] Проверен fallback через подставной заведомо неверный ключ с повышенным приоритетом: Router вернул успешный ответ другим источником; error counter тестовой пары увеличился; временный ключ удалён.
- [x] Схема Registry обновлена с v9 до v10, применена к текущему пути `%LOCALAPPDATA%\APIRouter\database\router.db` с backup. Exact duplicate logical model groups сведены вручную безопасным способом: 108 записей источников стали 91 logical model; split override сохранён для будущих ручных разделений.
- [x] Regression tests проверяют exact ID auto-merge, сохранение manual split, разные ID/версии, отчёт об HTTP error в discovery.
- [ ] После этих изменений закончить полный test suite, пересобрать onefile и заменить Desktop EXE с backup/hash-check.

## Final provider integration/build status (2026-11-28)

- [x] Exact real Model IDs auto-merge across providers/keys; manual split leaves persistent `model_identity_overrides` and blocks silent remerge.
- [x] Current catalog reconciled: 15 exact duplicate groups, 17 excess logical records merged; final 91 logical models and 108 sources.
- [x] API credentials remain keyring-only; tests found no raw key strings in scanned DB/config/settings/log files.
- [x] Full suite **351 passed**; `compileall`, Node syntax, pip dependency check pass.
- [x] PyInstaller onefile `dist/APIRouter.exe`: 391 706 271 bytes, SHA-256 `209F689006C9BEDA71174D228F9ACFFFEE2AB97B41EFF2955A77ED370B997D11`.
- [x] Frozen GUI startup/graceful close; frozen Proxy child returned health 200 with only a synthetic key and no provider request.
- [x] Desktop executable backed up, replaced, and SHA-256 matched the build.
- [x] Live Router smoke: XPiki 19 models, Codex Relay 84 models; short completions and shared-ID routing succeeded. Router failover from a synthetic bad high-priority key to a valid provider succeeded; synthetic credential removed.
- [x] Other posted endpoints that rejected model listing or provided IDs are represented as disabled credentials/sources; no key was deleted. See design appendix for per-provider status.
- [ ] Clean Windows VM/install test is unavailable in this environment.
