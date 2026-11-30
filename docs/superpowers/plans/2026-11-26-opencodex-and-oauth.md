# OpenCodex Custom Provider + OAuth — Plan

> **For agentic workers:** Use TDD for each behavior. The project directory has no Git metadata; before replacing any existing file, save a timestamped neighboring `.bak` copy.

**Goal:** Make the standalone Router a reliable Custom OpenAI-compatible provider for OpenCodex v2.100.10, then add only provider-specific OAuth flows that are documented and appropriate for API access.

**Architecture:** OpenCodex remains the client-side gateway. It connects to this app as a Custom `openai-chat` provider at `http://127.0.0.1:<port>/v1` using the Router's local master key. Router groups manually selected upstream sources and keeps their credentials in Windows Credential Manager. OAuth is owned by Router, is provider-specific, and must not depend on OpenCodex private sessions or undocumented token scraping.

**Tech Stack:** Existing Python 3.10, PySide6/QWebEngine/QWebChannel, LiteLLM Proxy in a separate process, SQLite Registry, Windows Credential Manager (`keyring`), pytest, PyInstaller one-file EXE.

**Spec:** User-confirmed OpenCodex Custom provider route; one upstream source belongs to one logical model group; same-computer-only listener; preserve per-key/per-model error escalation. User selected Azure Entra App Registration client credentials as the first OAuth path; interactive personal-account OAuth remains a separate later project.

## Global Constraints

- Do not replace the Python/PySide6 backend or remove existing working features.
- API keys and OAuth tokens belong only in Windows Credential Manager; never in SQLite, JSON/YAML, logs, JavaScript, or command-line arguments.
- New model sources are not auto-merged. A user explicitly chooses a logical model group.
- The local API is bound to loopback unless the user later requests LAN access.
- OAuth support is provider-specific. Do not copy OpenCodex account sessions, scrape private endpoints, or promise OAuth for arbitrary custom URLs.
- Preserve existing user data; back up each source file before editing and keep DB migrations additive.
- Update the desktop EXE only after tests and build validation pass.

## Review Focus

1. OpenCodex model namespaces must resolve to a single Router logical model, without accidentally changing the real upstream Model ID.
2. Streaming and tool-call Chat Completions must survive source fallback and not leak partial output from a failed source.
3. Expired/invalid OAuth tokens must not be logged; refresh failure must isolate only its credential.
4. OAuth account/subscription login may be restricted by provider terms and is not interchangeable with official API OAuth.
5. Loopback-only binding and one local master key must remain enforced for the single-computer setup.

## Tasks

### Task 1: Pin the OpenCodex v2.100.10 HTTP contract

**Files:** `tests/test_proxy_failure_callback.py` (modify), `tests/test_opencodex_compat.py` (create if tests can stay independent), `app/core/storage.py` only if a failing test proves a config defect.

- [x] Add an end-to-end test for bearer auth, `GET /v1/models`, `POST /v1/chat/completions`, streaming SSE, tool calls, and fallback; it uses the public model ID after OpenCodex strips its provider namespace.
- [x] Run the new test against the existing backend: pass. No production-code fix was needed for the tested Custom/openai-chat contract.
- [x] Run the full suite: 114 passed. Run Python compile, Node syntax check and `pip check`.

### Task 2: Document connection in OpenCodex

**Files:** `FIRST_RUN_RU.md` (modify after backup), `docs/OpenCodex-v2.100.10.md` (create).

- [x] Document Custom provider selection, `openai-chat`, Base URL ending in `/v1`, local Router key, provider/model namespace, and model refresh in `docs/OpenCodex-v2.100.10.md`.
- [x] State that OpenCodex's built-in Codex/Responses route is distinct and unchanged.
- [x] Document that local mock tests verify protocol/fallback, not real provider credentials, access or billing.

### Task 3: OAuth feasibility and secure boundary

**Files:** `docs/oauth-provider-support.md` (create), then focused tests/source modules chosen from the evidence matrix.

- [x] Scope the first provider to Azure OpenAI / Microsoft Entra based on LiteLLM's documented per-deployment token refresh; defer unrelated OAuth providers until individually verified.
- [x] Confirm scope: user accepted official API OAuth only where third-party proxy use is supported; subscription/CLI flows that are prohibited or undocumented remain out of Router.
- [x] Record the OAuth boundary and implemented Azure service-principal flow in `docs/oauth-support.md`.
- [x] User chose official Azure Entra App Registration client credentials as first OAuth flow; this is service-principal OAuth, not a personal-account sign-in.
- [x] Add per-credential `auth_type` and non-secret auth metadata with an additive SQLite migration; keep Client Secret only in keyring.
- [x] Generate LiteLLM Azure deployment config with an environment reference for Client Secret and Entra parameters; LiteLLM's Azure integration owns access-token acquisition/refresh.
- [x] Add native secret prompt and Azure credential form; JavaScript never receives the Client Secret.
- [x] Add tests for keyring-only storage, redaction, migration backup, Entra token helper errors, and isolated Proxy startup/model listing.
- [x] Run full pytest suite (125 passed), dependency check, syntax checks, PyInstaller one-file build, and isolated frozen EXE smoke tests.
- [ ] Add further official OAuth adapters only after verifying terms, keyring-only refresh, and packaged runtime.

### Task 4: Full verification and desktop delivery

**Files:** final PyInstaller EXE and desktop copy; relevant docs.

- [x] Run `pip check`, Python compile, Node syntax check, and full pytest suite (125 passed).
- [x] Run the rebuilt onefile Proxy with Azure Entra-shaped config; health and `/v1/models` passed, fake client secret was absent from output, and the process tree stopped.
- [x] Launch the rebuilt onefile GUI with an isolated data directory; SQLite initialized and a QtWebEngine Chromium renderer process started.
- [x] Back up and replace the desktop `APIRouter.exe`; its SHA-256 matches the rebuilt `dist` executable.

## Current Known Gap

The OpenCodex Custom `openai-chat` contract is covered with local tests, but Azure inference has not been exercised against a real Azure tenant/deployment because no user Entra configuration is available. The local Azure smoke test proves the separate LiteLLM process loads the Entra model config and publishes the manual deployment ID; it does not prove Azure RBAC, billing, or upstream inference. Browser-based personal-account OAuth and Vertex OAuth remain unsupported.
