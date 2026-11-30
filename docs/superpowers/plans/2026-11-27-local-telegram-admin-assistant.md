# Local Telegram Admin Assistant — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox syntax for tracking. No Git metadata exists in this workspace; back up existing files before modifying them.

**Goal:** Fix the Router window chrome and add a local-only assistant that imports provider/model/link metadata from pasted posts. Direct Telegram account access is not included in this build.

**Architecture:** Keep the Python 3.10/PySide6 GUI, QWebChannel, SQLite registry, keyring, and separate LiteLLM Proxy. Run local inference in background workers. Use a strict parser/validator around model output; save provider/model/link metadata only. API-key strings found in posts are masked and never persisted or routed.

**Tech Stack:** Existing Python 3.10, PySide6, PyInstaller, SQLite and keyring; local inference is Qwen2.5-1.5B-Instruct GGUF Q4_K_M with a pinned AVX2/no-AVX-512 llama-cpp-python CPU wheel.

**Spec:** User-approved local paste analysis. Post text never goes to cloud inference. Provider API keys found in public posts are masked and never saved or routed. No Telegram account login or channel scanning is shipped in this build.

## Global Constraints

- Bind application API to loopback; retain LiteLLM Proxy as its own process.
- Do not request or process third-party account sessions or login codes in this build.
- Do not persist raw post text or API-key candidates in SQLite, JSON/YAML, logs, or JavaScript.
- Stage 1 imports remain disabled until reviewed by the user; no automatic paid/provider test requests.
- The local assistant may learn non-secret corrections, but must not rewrite or execute application code. Parser/schema changes ship with app updates.
- All long-running inference, Telegram, network and model-download work runs off the GUI thread.
- Back up every modified source/config file and existing EXE. Rebuild and update the desktop app only after verification.

## Review Focus

1. Model output invents or misattributes a key/model/link — every imported field must cite source text and pass deterministic validation; uncertain items remain drafts.
2. A candidate API key leaks through logs, QWebChannel, databases or reports — test all boundaries with canary secrets.
3. A local model invents provider/model/link metadata — require exact source evidence and user review.
4. GUI blocks during model download, inference or Telegram history scan — test Qt remains responsive and cancellation works.
5. The native drag area overlaps window controls or fails when maximized — test titlebar hit regions and native move fallback.

## Tasks

### Task 1: Repair window move and app icon

**Files:** `app/ui/web_window.py`, `router_onefile.spec`, `router.spec`, `tests/test_window_chrome.py`.

- [x] Add tests for titlebar hit-testing/native move fallback, provided `.ico`, and both frozen build specs.
- [x] Make titlebar move use Qt's system move and Windows `WM_NCLBUTTONDOWN` fallback, excluding window controls.
- [x] Set the Qt application/window icon and embed `иконка/API Router.ico` in both PyInstaller specs.
- [x] Frozen GUI smoke confirmed SQLite initialization and QtWebEngine renderer; EXE build log embedded the ICO and desktop shortcut now targets the updated EXE with its embedded icon. Drag hit-testing/native move fallback are covered by automated tests.

### Task 2: Local assistant runtime and extraction schema

**Files:** new `app/core/assistant/` modules, `requirements.txt`, PyInstaller spec, tests for model adapter/extraction.

- [x] Pin the Qwen model revision/size/LFS SHA-256 and Apache-2.0 license. The upstream Windows wheel crashed on this Ryzen 5 4600G with `STATUS_ILLEGAL_INSTRUCTION`; rebuild llama-cpp-python 0.3.38 with AVX2 enabled, AVX-512/native-host tuning disabled. Verified backend init and real model inference.
- [x] Download the model to `%LOCALAPPDATA%\APIRouter\runtime\models\<revision>` with atomic file replacement and SHA-256 verification; keep weights outside the EXE.
- [x] Define structured candidate/result schema, source-evidence validation, link sanitization, and secret-free public reports.
- [x] Add deterministic metadata validation, persistent provider/model-candidate/link records, category assignment, and rollback on import failure. API keys found in posts are not saved.
- [ ] Add a UI for recording non-secret user corrections; current update behavior is shipped through Router version updates.

### Task 3: Stage 1 pasted-post import

**Files:** assistant import service, SQLite migration/repository, `app/ui/web_bridge.py`, `app/web/app.js`, GUI tests.

- [x] Add a local paste/import screen; post text only goes to the local model worker.
- [x] Extract and save source-evidenced provider/model/category/link metadata automatically; report key candidates only as masks.
- [x] Never copy API-key strings from posts into the keyring, SQLite, configuration or routing.
- [x] Warn and require an explicit confirmation when enabling a provider key or model source; remind that posted credentials need authorization and provider usage can be billable.
- [x] Test valid/ambiguous/malformed model output, source evidence, categories, links, and absence of post keys from keyring/database/reports.

### Task 4: Stage 2 Telegram user-client ingestion

**Status:** Deferred and disabled in this build. Direct account login, personal-history scanning and posting as the user are not available here. Revisit only with appropriate adult-led review and the account owner's informed permission.

### Task 5: Build, delivery and end-to-end verification

**Files:** tests, docs, `dist/APIRouter.exe`, desktop application copy.

- [x] Run full pytest assertions (151 passed; native Qt teardown issue noted below), `pip check`, Python compile, Node syntax check and local-model hash/inference smoke.
- [x] Verify window hit-testing/icon, Stage 1 metadata import, frozen GUI/QtWebEngine and Proxy/model-list smoke.
- [x] Rebuild final one-file EXE, copy to desktop with backups and verify matching hashes.
- [x] Document model download size/license, Telegram API ID/hash setup, account/session risks, and remaining limits in `docs/local-telegram-assistant.md`.

## Known Boundaries

- This is not a literal distillation of the hosted assistant's private model weights. It is a task-specific local model plus deterministic validation and user corrections.
- Direct Telegram account login/history scanning is not shipped in this build.
- A local model can still misunderstand posts; imports are drafts, uncertain values require user review, and no provider request is sent automatically.
- Publicly posted keys are not proof of permission. The Router masks them and never saves them; only add a credential separately if it was issued for you and its terms are understood.
- The complete pytest suite reported all tests passing, but this Windows/PySide6 build intermittently exits with a native access violation after the pytest summary during interpreter shutdown; the GUI test modules pass when run individually.
