# Подключение API Router к OpenCodex 2.100.10

Проверено по Custom Gateway и `openai-chat` в OpenCodex `v2.100.10`.

## Добавить Router

1. Запустите API Router и LiteLLM Proxy.
2. В OpenCodex откройте **Providers → Add provider → Custom**.
3. Выберите адаптер **`openai-chat`**.
4. Укажите:

```text
Base URL: http://127.0.0.1:4000/v1
API key: локальный master key API Router
```

Используйте фактический host/port, показанный на главной странице Router. Base URL заканчивается на `/v1`; не добавляйте `/chat/completions`.

## Выбор модели

В OpenCodex обновите каталог моделей Custom provider. Router покажет публичные ID логических моделей и алиасы. OpenCodex отображает модель с собственным префиксом провайдера, например `api-router/sonnet-5-5`; это имя используется внутри OpenCodex.

Перед отправкой `openai-chat` снимает префикс выбранного провайдера и отправляет Router исходный ID модели в запросе Chat Completions. Router затем находит эту логическую модель и выбирает настроенный пользователем источник. Upstream Model ID и ключи провайдеров не раскрываются OpenCodex.

## Маршрут запроса

```text
OpenCodex Custom/openai-chat
    → http://127.0.0.1:<port>/v1/chat/completions
    → API Router (локальный master key)
    → выбранный источник: provider + credential + реальный Model ID
```

Router подключается как **дополнительный** провайдер OpenCodex. Встроенный Codex-маршрут OpenCodex (Responses API) и остальные провайдеры не заменяются и не перенастраиваются. Запросы к Router идут только когда в OpenCodex выбрана его модель.

## Важно

- Входящий ключ OpenCodex — локальный master key Router; это не upstream API-ключ.
- Все upstream ключи хранятся отдельно в Windows Credential Manager.
- Один источник относится к одной логической модели; Router не объединяет разные модели автоматически.
- OpenCodex Custom использует Chat Completions. Маршрут OpenCodex Responses/Codex — отдельный протокол и данной инструкцией не включается.
- Используйте `127.0.0.1`: оба приложения работают на одном компьютере, поэтому открывать API в локальную сеть не нужно.

## Проверяемый smoke-test

В `tests/test_proxy_failure_callback.py::test_opencodex_custom_provider_chat_streaming_and_tool_calls` Router проверяется с локальным OpenAI-compatible upstream: `GET /v1/models`, `POST /v1/chat/completions`, streaming SSE, tool call и Bearer-auth. В тесте нет реальных ключей и платных запросов.
