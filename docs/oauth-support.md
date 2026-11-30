# OAuth в API Router: границы и статус

## Что уже подтверждено

- У Router есть собственный локальный master key для OpenCodex. Это ключ доступа к Router, а не OAuth credential upstream-провайдера.
- OpenCodex 2.100.10 хранит собственные provider auth modes и обновляет OAuth tokens в своём runtime. Эти токены автоматически не передаются при вызове OpenAI-compatible Custom provider.
- OpenCodex Custom provider посылает в Router Chat Completions с локальным Router key. Router обязан отдельно владеть и обслуживать upstream credential.
- OAuth нельзя включить одной общей настройкой для произвольного Base URL. Authorization URL, client registration, scopes, token exchange, refresh и правила использования задаются каждым провайдером отдельно.

## Политика реализации

1. API keys остаются универсальным способом подключения поддерживаемых LiteLLM adapters.
2. В Router добавляются только официально документированные OAuth flows, которые дают токен для соответствующего API и допускают использование через внешний локальный proxy.
3. Не копируем private sessions/cookies/token caches из OpenCodex, Codex CLI, Claude Code или других клиентов; не обращаемся к undocumented endpoints.
4. Не реализуем OAuth-потоки для подписок, если провайдер запрещает или ограничивает сторонний proxy. В частности, OpenCodex v2.100.10 provider guide предупреждает о возможных ограничениях аккаунта Anthropic/Claude при проксировании трафика. См. [официальное руководство OpenCodex](https://github.com/lidge-jun/opencodex/blob/v2.100.10/docs-site/src/content/docs/guides/providers.md).
5. OAuth refresh/access tokens, если конкретный flow будет реализован, хранятся только в Windows Credential Manager; OpenCodex получает только локальный ключ Router.

## Реализовано первым: Azure OpenAI / Microsoft Entra

Поддержан официальный **client credentials flow** для Entra App Registration:

- Создайте Provider с LiteLLM Adapter `azure` и Base URL ресурса, например `https://<resource>.openai.azure.com`.
- На странице API Keys нажмите Azure Entra OAuth и укажите Tenant ID, Client ID и deployment ID.
- Client Secret вводится в системном окне Python; он сохраняется только в Windows Credential Manager.
- В SQLite остаются только тип авторизации, Tenant ID, Client ID и ссылка на keyring-запись.
- YAML содержит только `os.environ/<credential-ref>` для client secret; Router добавляет секрет в окружение дочернего LiteLLM Proxy без аргументов командной строки.
- LiteLLM создаёт Entra token provider для Azure-модели и обновляет короткоживущий access token. Сам access token не сохраняется в файлы и не передаётся JavaScript.
- Deployment ID добавляется вручную: Azure OpenAI API `/models` сообщает семейства моделей, а не deployment names, которые нужны для маршрутизации. Обнаружение не должно создавать из них неработающие маршруты.
- «Проверить» подтверждает, что Entra выдала access token. Права на конкретный Azure deployment подтверждаются только реальным запросом к нему.

Это **не интерактивная кнопка входа в личный аккаунт**. Нужны App Registration и настроенные права доступа/RBAC к Azure OpenAI. Router не принимает токены подписок и не подменяет API billing.

### Безопасность и ограничения

- Client Secret хранится только в Windows Credential Manager; не добавляйте его в форму HTML, конфиг или аргументы процесса.
- LiteLLM получает secret через `os.environ` в своём отдельном процессе и использует официальную Entra-интеграцию для обновления токенов.
- Если Proxy уже запущен, новая/заменённая credential требует перезапуска Proxy; GUI делает это через фоновой поток.
- Проверка конфигурации и `/v1/models` выполнена на локальном LiteLLM Proxy без обращения к реальному Azure ресурсу. Реальный inference требует Tenant ID, App Registration, Client Secret, RBAC и существующего deployment.

## Статус остальных вариантов

Интерактивный OAuth пользователя (authorization code + PKCE), Google Vertex ADC и OAuth провайдеров OpenCodex пока не реализованы. Для каждого потребуется отдельная проверка официальных условий, keyring-only обновление токенов и фактический Proxy/EXE тест.

## Кандидаты для отдельной проверки

| Вариант | Что известно | Решение для Router |
|---|---|---|
| OpenAI Platform API | Стандартный путь — API key. Режим ChatGPT/Codex passthrough в OpenCodex пересылает входные заголовки самого OpenCodex, а не создаёт универсальный Router token. | API key. Не копировать сессию OpenCodex. |
| Anthropic/Claude account OAuth | OpenCodex поддерживает собственный OAuth-адаптер, но предупреждает о риске ограничений аккаунта при стороннем proxy. | Не проксировать subscription token. Использовать API key только согласно условиям Anthropic. |
| Azure OpenAI / Microsoft Entra | LiteLLM получает/обновляет токен для Entra service principal при per-deployment `tenant_id`, `client_id`, `client_secret`. | Client credentials flow реализован; интерактивный user OAuth отдельно. |
| Google Vertex AI | LiteLLM документирует Application Default Credentials (включая `gcloud auth application-default login`) и service accounts. | Кандидат, но стандартный ADC хранит credential вне Windows Credential Manager; сначала нужен keyring-совместимый способ хранения/refresh. |
| OAuth-провайдеры OpenCodex (Copilot, Cursor, Kiro, Antigravity и др.) | Это provider-specific OAuth внутри OpenCodex; доступность такого flow не означает право использовать токен во внешнем Router. | Не переносить token/session автоматически. Проверять публичную API OAuth документацию и условия каждого провайдера отдельно. |

Источники: [OpenCodex v2.100.10 provider guide](https://github.com/lidge-jun/opencodex/blob/v2.100.10/docs-site/src/content/docs/guides/providers.md), [LiteLLM Azure auth](https://docs.litellm.ai/docs/providers/azure/), [LiteLLM Vertex auth](https://docs.litellm.ai/docs/providers/vertex).
