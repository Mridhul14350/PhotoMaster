# Same-Tab Print Agent Handoff Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Connect the Print Studio tab that launched the Windows Print Agent by delivering its one-time handoff through a local rendezvous service.

**Architecture:** Keep the existing Print API on its OS-assigned ephemeral port and add a minimal rendezvous listener at `127.0.0.1:4318`. The browser polls that listener with a random launch key, receives the ephemeral port and one-use ticket, then continues through the existing Bearer session flow.

**Tech Stack:** Python 3.12, FastAPI, Uvicorn, TypeScript, React, Node test runner, Playwright.

**Spec:** [2026-12-31-same-tab-print-agent-design.md](../specs/2026-12-31-same-tab-print-agent-design.md)

## Global Constraints

- The rendezvous listener binds only to `127.0.0.1:4318`; the Print API keeps its OS-assigned ephemeral loopback port.
- Only the exact production Origin or explicitly opted-in development Origin is accepted.
- The launch key and handoff ticket are single-use and expire after 60 seconds.
- The existing API session remains a 30-minute Bearer token.
- Photo operations remain local and connection never starts a print job.
- Do not open the system-default browser for the callback.
- Do not expose launch keys, tickets, or session tokens in errors or logs.
- If the browser denies loopback access, show a safe recoverable error; do not bypass the permission.
- Other processes running as the same Windows user are outside the threat model.

## Review Focus

- Malformed, duplicate, or unexpected protocol parameters must be rejected before starting either listener. Test in Task 2.
- Invalid, replayed, expired, or wrong-Origin launch keys must not yield an API port or ticket. Test in Task 1.
- CORS preflight must allow only the exact Origin and `Authorization` header. Test in Task 1.
- If port 4318 is occupied, the ephemeral API socket must close and the UI must show a safe rendezvous failure. Test in Tasks 2 and 3.
- If the rendezvous becomes reachable late or never becomes reachable, the tab must connect within the bounded wait or recover without retaining a stale key. Test in Task 3.
- If loopback access is denied by the browser, the UI must report a recoverable rendezvous error without leaking the launch key. Test in Task 3.

---

### Task 1: Rendezvous Store and HTTP Endpoint

**Files:**
- Modify: `services/print-agent/src/photomaster_print/security.py`
- Create: `services/print-agent/src/photomaster_print/api/rendezvous.py`
- Test: `services/print-agent/tests/test_rendezvous.py`

**Interfaces:**
- Produces `RendezvousStore.register(launch_key: str, api_port: int, ticket: str, now: float) -> None`.
- Produces `RendezvousStore.consume(launch_key: str, origin: str, now: float) -> tuple[int, str]`; the tuple is `(api_port, ticket)`.
- Produces `create_rendezvous_app(store: RendezvousStore, allowed_origin: str) -> FastAPI`, exposing `POST /api/rendezvous/exchange` with `Authorization: Bearer <launch_key>` and JSON `{ "port": number, "handoff": string }`.
- Uses the existing exact-origin allowlist and 60-second launch/ticket lifetime; consumed launch keys cannot return the handoff again.

- [ ] **Step 1: Write failing tests** for one-use success, wrong-Origin rejection, invalid/replayed/expired keys, and preflight allowing only `Authorization`.
- [ ] **Step 2: Run** `Set-Location services\print-agent; python -m unittest discover -s tests -p test_rendezvous.py -v`. Expected: the new store/app behavior is missing.
- [ ] **Step 3: Implement** the bounded in-memory rendezvous store and minimal FastAPI endpoint. Store only a digest of the launch key; return no credential in error bodies.
- [ ] **Step 4: Re-run** `Set-Location services\print-agent; python -m unittest discover -s tests -p test_rendezvous.py -v`. Expected: all rendezvous tests pass.

### Task 2: Protocol and Dual Listener Lifecycle

**Files:**
- Modify: `services/print-agent/src/photomaster_print/protocol.py`
- Modify: `services/print-agent/src/photomaster_print/cli.py`
- Modify: `services/print-agent/tests/test_protocol.py`
- Modify: `services/print-agent/tests/test_cli.py`

**Interfaces:**
- `LaunchRequest` carries the exact allowed `return_url` and a validated 32-byte `launch_key`.
- Protocol query shape is exactly `return=<allowed-return-url>&launch=<64 lowercase hex characters>`.
- A protocol launch starts the existing ephemeral API and the rendezvous app on `127.0.0.1:4318`, registers `{port, ticket}`, and does not open a browser. `serve` remains available for diagnostics without a launch key.

- [ ] **Step 1: Write failing tests** for exact launch URI parsing, both-origin launch registration, two-listener startup/shutdown, no `open_url` call, and rendezvous-port bind failure closing the ephemeral socket.
- [ ] **Step 2: Run** `Set-Location services\print-agent; python -m unittest discover -s tests -p test_protocol.py -v; python -m unittest discover -s tests -p test_cli.py -v`. Expected: launch-key and rendezvous lifecycle assertions fail.
- [ ] **Step 3: Implement** strict protocol parsing and coordinated startup/shutdown for the two loopback listeners. Preserve current API port allocation and existing `serve` behavior.
- [ ] **Step 4: Re-run** `Set-Location services\print-agent; python -m unittest discover -s tests -p test_protocol.py -v; python -m unittest discover -s tests -p test_cli.py -v`. Expected: all protocol and CLI tests pass.

### Task 3: Same-Tab UI Polling

**Files:**
- Modify: `apps/web/src/ui/print/agent.ts`
- Modify: `apps/web/src/ui/print/PrintStudio.tsx`
- Modify: `apps/web/tests/core/print-agent.test.ts`
- Modify: `apps/web/tests/e2e/print-studio.spec.ts`

**Interfaces:**
- `generatePrintAgentLaunchKey(): string` returns 32 random bytes encoded as 64 lowercase hex characters.
- `printAgentLaunchUrl(returnUrl: string, launchKey: string): string` accepts only the existing exact public and development return URLs.
- `waitForPrintAgentRendezvous(launchKey: string, fetchImpl?: typeof fetch): Promise<PrintAgentHandoff>` polls `http://127.0.0.1:4318/api/rendezvous/exchange` using Bearer auth, validates `{port, handoff}`, and rejects after 30 seconds with a safe rendezvous code.
- `PrintStudio` starts polling in the originating tab, passes the returned handoff to `connectWithHandoff`, and never stores the launch key in `localStorage` or navigates to a callback.

- [ ] **Step 1: Write failing unit tests** for key format, launch URL validation, delayed rendezvous success, invalid response, safe timeout, and request headers/body.
- [ ] **Step 2: Run** `.\node_modules\.bin\tsx.cmd --test apps/web/tests/core/print-agent.test.ts`. Expected: missing rendezvous API and new launch URI contract fail.
- [ ] **Step 3: Implement** launch-key generation, bounded polling, safe diagnostics, and same-tab connection flow.
- [ ] **Step 4: Update the e2e fake agent** to serve the rendezvous response; assert the current page connects without navigation or credential leakage.
- [ ] **Step 5: Run** `.\node_modules\.bin\playwright.cmd test --config playwright.config.ts apps/web/tests/e2e/print-studio.spec.ts`. Expected: all Print Studio browser tests pass.

### Task 4: Documentation and Real-Tab Verification

**Files:**
- Modify: `services/print-agent/README.md`
- Verify: focused Python tests, frontend typecheck/build, Print Studio e2e, current integrated browser tab

**Interfaces:**
- Document the `127.0.0.1:4318` rendezvous, ephemeral API port, exact-Origin rule, and local-only one-use handoff.

- [ ] **Step 1: Update** the README launch/handoff description to remove the system-browser callback and explain the local rendezvous.
- [ ] **Step 2: Run** `Set-Location services\print-agent; python -m unittest discover -s tests -v`. Expected: all Python tests pass.
- [ ] **Step 3: Run** `.\node_modules\.bin\tsc.cmd --noEmit`, build and prerender, and the Task 3 e2e command. Expected: typecheck/build and all targeted e2e tests pass.
- [ ] **Step 4: Click Open Print Agent in the supplied integrated browser tab** and verify it reaches connected status through the real loopback rendezvous. Do not select a photo or print.
- [ ] **Step 5: Run** `git diff --check`. Expected: no whitespace errors.
