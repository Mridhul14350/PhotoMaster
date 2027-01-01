# Print Agent Shared-Token Connection Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the browser-launched Print Agent handoff with an explicit loopback URL and shared Bearer token that reconnects after refresh and remains valid while the agent runs.

**Architecture:** The Python agent reads a high-entropy token from `PHOTOMASTER_PRINT_TOKEN`, stores only its digest, and authorizes every API request directly. Print Studio validates the loopback URL, sends the token as Bearer auth, saves the connection in per-tab `sessionStorage`, and reconnects on refresh. Exact-origin checks remain; the old protocol/rendezvous is removed except for an explicit protocol-uninstall cleanup command.

**Tech Stack:** Python 3.10+, FastAPI, Uvicorn, React, TypeScript, Node test runner, Playwright.

**Spec:** `docs/superpowers/specs/2026-12-31-print-agent-shared-token-design.md`

## Global Constraints

- No remote service, photo upload, analytics, or external credentials.
- Do not bind the agent to a LAN interface or accept arbitrary origins.
- Do not store the shared token in `localStorage` or any shared/server storage.
- `sessionStorage` is accessible to scripts running in the page and lasts for that tab until it is closed or the user disconnects.
- The configured token does not expire while the agent process is running.
- Production origin is the default; `serve --allow-dev-origin` permits only `http://127.0.0.1:4319`.
- Connection must not open a photo or queue a print job.
- Keep an explicit `uninstall-protocol` cleanup command; do not register or automatically alter the Windows registry.

## Review Focus

- A refresh with a dead/stale agent URL must show a recoverable connection error and preserve the entered connection for retry; cover in the Print Studio refresh e2e test.
- Malformed saved `sessionStorage` data must not trigger a request or a false connected state; cover in the saved-connection core test and e2e test.
- Unavailable browser `sessionStorage` must produce a visible error instead of silently claiming refresh persistence; cover in the connection storage tests.
- Hostnames, IPv6, non-loopback hosts, invalid ports, credentials, paths, query strings, and fragments must be rejected before fetch; cover in API URL parser tests.
- A hostile Origin or an unapproved development Origin must remain rejected; cover in Python API and CLI tests.
- The new connection form must remain keyboard-usable and fit the existing mobile Print Studio layout; cover in the focused Print Studio e2e check.

---

## File Map

- `services/print-agent/src/photomaster_print/security.py`: replace expiring handoffs/sessions with a validated, non-expiring process token.
- `services/print-agent/src/photomaster_print/api/app.py`, `api/routes.py`, `models.py`: apply direct Bearer auth to every route and remove session exchange.
- `services/print-agent/src/photomaster_print/cli.py`, `protocol.py`: require the environment token, support exact dev-origin opt-in, keep explicit protocol uninstall only.
- `services/print-agent/src/photomaster_print/api/rendezvous.py` and `tests/test_rendezvous.py`: delete the rendezvous implementation and its tests.
- `services/print-agent/tests/test_security.py`, `test_api.py`, `test_cli.py`, `test_protocol.py`: replace handoff/session tests with shared-token, origin, startup, and uninstall tests.
- `services/print-agent/README.md`: document token generation, PowerShell setup, startup URL, and old-registration cleanup.
- `apps/web/src/ui/print/agent.ts`: define and validate the connection, and read/write/clear its per-tab saved form.
- `apps/web/src/ui/print/api.ts`: accept a direct connection and send its configured Bearer token.
- `apps/web/src/ui/print/PrintStudio.tsx`, `print.css`: add URL/token form, direct connect, refresh reconnect, visible errors, and Disconnect.
- `apps/web/tests/core/print-agent.test.ts`, `print-api.test.ts`: cover URL, saved-state, and Bearer behavior.
- `apps/web/tests/e2e/print-studio.spec.ts`: replace launch/handoff flows with direct connection, refresh, disconnect, errors, and no-side-effect coverage.

## Task 1: Replace Python Handoff Authentication With a Shared Token

**Files:**
- Modify: `services/print-agent/src/photomaster_print/security.py`
- Modify: `services/print-agent/src/photomaster_print/api/app.py`
- Modify: `services/print-agent/src/photomaster_print/api/routes.py`
- Modify: `services/print-agent/src/photomaster_print/models.py`
- Modify: `services/print-agent/src/photomaster_print/cli.py`
- Modify: `services/print-agent/src/photomaster_print/protocol.py`
- Delete: `services/print-agent/src/photomaster_print/api/rendezvous.py`
- Modify: `services/print-agent/tests/test_security.py`
- Modify: `services/print-agent/tests/test_api.py`
- Modify: `services/print-agent/tests/test_cli.py`
- Modify: `services/print-agent/tests/test_protocol.py`
- Delete: `services/print-agent/tests/test_rendezvous.py`
- Modify: `services/print-agent/README.md`

**Interfaces:**
- Produces `ConnectionToken(token: str)` with `validate(candidate: str) -> bool`; constructor rejects tokens shorter than 32 characters and stores a SHA-256 digest; validation uses `hmac.compare_digest`.
- Produces `create_app(application: AgentApplication, connection_token: ConnectionToken, allowed_origin: str = PRODUCTION_ORIGIN) -> FastAPI`; every route, including `/api/health`, requires the configured Bearer token.
- Produces `create_router(application: AgentApplication) -> APIRouter`; remove `/api/session/exchange` and `SessionResponse`.
- CLI reads `PHOTOMASTER_PRINT_TOKEN` before runtime or socket creation. `serve` defaults to production origin; `serve --allow-dev-origin` selects only the exact existing development origin.
- `uninstall-protocol` remains explicit and removes only an exact registration owned by this application. Protocol install, URI parsing, launch keys, rendezvous, and automatic registry changes are removed.

- [x] **Step 1: Add failing shared-token, API-auth, and CLI tests**

Add tests that verify missing/short environment tokens prevent startup before socket binding; valid tokens authorize protected routes; missing/wrong tokens and wrong origins fail; `serve` reports the loopback API URL but never the token; development origin requires the explicit flag; and the uninstall command removes only an owned registration.

- [x] **Step 2: Run focused Python tests and confirm the new cases fail**

Run from `services/print-agent`:

```powershell
$env:PYTHONPATH = "src"
python -m unittest discover -s tests -p "test_security.py" -v
python -m unittest discover -s tests -p "test_api.py" -v
python -m unittest discover -s tests -p "test_cli.py" -v
python -m unittest discover -s tests -p "test_protocol.py" -v
```

Expected: new shared-token tests fail because the token-auth API and CLI environment handling do not exist yet.

- [x] **Step 3: Implement direct token authorization and CLI startup**

Implement `ConnectionToken`, wire it into `create_app`, require the environment token before runtime creation, retain loopback ephemeral binding, print the full API URL without the token, and make dev-origin support explicitly opt-in. Remove rendezvous/session exchanges and launch protocol behavior while keeping the safe explicit uninstaller.

- [x] **Step 4: Remove obsolete tests/data and document terminal setup**

Remove `RendezvousStore`, `HandoffStore`, `SessionResponse`, protocol registration/launch support, the rendezvous app, and tests for those paths. Keep tests for safe uninstallation. Update the README with a `secrets.token_urlsafe(32)` PowerShell example, `PHOTOMASTER_PRINT_TOKEN`, `serve`, optional `--allow-dev-origin`, and the one-time uninstall command.

- [x] **Step 5: Run the focused Python tests and confirm they pass**

Repeat the four focused `unittest discover` commands from Step 2. Expected: all selected tests pass; no rendezvous listener, session exchange, or token disclosure remains.

## Task 2: Add Direct UI Connection and Refresh Persistence

**Files:**
- Modify: `apps/web/src/ui/print/agent.ts`
- Modify: `apps/web/src/ui/print/api.ts`
- Modify: `apps/web/src/ui/print/PrintStudio.tsx`
- Modify: `apps/web/src/ui/print/print.css`
- Modify: `apps/web/tests/core/print-agent.test.ts`
- Modify: `apps/web/tests/core/print-api.test.ts`
- Modify: `apps/web/tests/e2e/print-studio.spec.ts`

**Interfaces:**
- `PrintAgentConnection` is `{ apiBaseUrl: string; connectionToken: string }`.
- `normalizePrintAgentApiUrl(value: string): string` accepts only `http://127.0.0.1:<valid-port>` with no credentials, non-root path, query, or fragment.
- `readSavedPrintAgentConnection(storage: Storage): PrintAgentConnection | null`, `savePrintAgentConnection(storage: Storage, connection: PrintAgentConnection): void`, and `clearSavedPrintAgentConnection(storage: Storage): void` use one versioned `sessionStorage` key. Corrupt stored values and storage exceptions must surface as connection errors, not success-shaped defaults.
- `createPrintApi(connection: PrintAgentConnection, fetchImpl?: typeof fetch): PrintApi` sends `Authorization: Bearer <connectionToken>` directly to the validated URL.

- [ ] **Step 1: Add failing core tests for URL validation, storage, and direct auth**

Test valid loopback URLs; reject malformed/non-loopback URLs and URL credentials; test save/read/clear through a fake `Storage`; reject malformed saved state; verify API calls use the configured Bearer token and do not call a session-exchange endpoint.

- [ ] **Step 2: Run the two focused web core test files and confirm the new cases fail**

Run from the repository root:

```powershell
pnpm exec tsx --test --test-concurrency=1 apps/web/tests/core/print-agent.test.ts apps/web/tests/core/print-api.test.ts
```

Expected: direct-connection and saved-state tests fail against the existing handoff/session model.

- [ ] **Step 3: Implement connection parsing, session storage, and API auth**

Replace launch/handoff helpers with the `PrintAgentConnection` type, strict URL parsing, and storage helpers. Update `createPrintApi` to validate the URL and authorize requests with the direct configured token.

- [ ] **Step 4: Add failing Print Studio e2e coverage**

Add tests for connecting with manually entered URL/token without opening a photo or queuing a job; automatic reconnect after same-tab refresh; Disconnect clearing saved credentials; rejected credentials and malformed saved state remaining recoverable without exposing the token; storage failure being visible; and keyboard/mobile usability of the URL/token form.

- [ ] **Step 5: Run the targeted Print Studio e2e cases and confirm the new cases fail**

Run from the repository root:

```powershell
pnpm exec playwright test apps/web/tests/e2e/print-studio.spec.ts --grep "configured URL|page refresh|Disconnect|saved state|storage|keyboard"
```

Expected: the selected new connection tests fail because the UI still launches the custom protocol.

- [ ] **Step 6: Implement the UI form and refresh-safe connection state**

Replace the protocol link and rendezvous polling with accessible API URL and password-style token fields. Save credentials before attempting connection, auto-read and reconnect on refresh, retain credentials after transient failures for retry, and add Disconnect to clear storage and connection state. Keep connection status/errors accessible, preserve the responsive connection-card layout, and ensure connecting does not invoke photo or print routes.

- [ ] **Step 7: Run focused core and e2e tests**

Repeat the core test command from Step 2 and the targeted Playwright command from Step 5. Expected: all selected tests pass, including refresh reconnection and no token leakage.

## Task 3: Verify the New Flow in the Attached Browser

**Files:**
- No additional source changes unless a focused validation failure exposes a directly related defect.

**Interfaces:**
- Uses the Python `serve` command, the UI form, and the same-tab storage behavior from Tasks 1 and 2.

- [ ] **Step 1: Check formatting and targeted regression coverage**

Run `git diff --check`, the focused Python commands from Task 1, the core test command from Task 2, and the targeted Print Studio Playwright command from Task 2. Do not run full repository suites.

- [ ] **Step 2: Replace the old running agent process**

Confirm the currently running process is the prior `photomaster_print serve` instance before stopping only that PID. Start the updated agent from `services/print-agent` in a terminal with `PHOTOMASTER_PRINT_TOKEN` set and `--allow-dev-origin` for the attached `127.0.0.1:4319` page. Confirm it listens on loopback and prints the API URL without printing the token.

- [ ] **Step 3: Verify actual browser connection and refresh**

In the attached Print Studio tab, enter the printed loopback URL and the same environment token. Confirm connection, reload the tab, and confirm it reconnects without re-entering either value. Confirm Disconnect clears the saved connection. Do not open a photo or submit a job. Record any browser local-network permission failure as a blocker rather than claiming success.
