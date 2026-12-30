> **From the plan header.** Its Global Constraints bind this task. The
> rest is context for the whole plan, not work for this task: your
> requirements are the Task 2 section after the line of dashes.

# Print Agent Vertical Slice Implementation Plan

**Goal:** Build a Windows 10/11 local Print Agent that connects to Print Studio, previews local JPEG/PNG/TIFF photos, discovers installed printers, and submits jobs through Windows GDI.

**Architecture:** Keep FastAPI transport, application orchestration, Pillow imaging, local SQLite state, and Windows printer/dialog adapters in separate package modules. The agent starts on loopback at an ephemeral port, accepts one exact-origin handoff, holds tickets/session tokens only in memory, and sends validated image layouts to an injected GDI adapter.

**Tech Stack:** Python 3.10+, FastAPI, uvicorn, Pillow, Windows-only pywin32, SQLite, unittest, and httpx-backed Starlette TestClient for API tests.

**Spec:** `docs/superpowers/specs/2026-12-31-print-agent-vertical-slice-design.md`; API and payload contract: `.design/docs/PHOTO_PRINT_SPEC.md` §§7.3–7.5; frontend consumer: `apps/web/src/ui/print/api.ts`.

## Global Constraints

- Support Windows 10 and Windows 11.
- The Local API listens only on `127.0.0.1` at an OS-assigned ephemeral port.
- Accept only the exact production origin `https://photomaster.example`; never use wildcard CORS.
- Keep photos, profiles, settings, and print logs on the user's computer; do not upload photos or add analytics.
- Support JPEG, PNG, and TIFF (8-bit and 16-bit); RAW decoding is excluded.
- The vertical slice does not implement ICC conversion, monitor profiling, soft-proofing, gamut analysis, saved presets, test targets, or packaging.
- For this slice, color ownership is driver-managed and `softProofApplied` is `false` with an explicit warning.
- Do not modify Windows registry state on import or normal startup; protocol registration and removal are explicit commands.
- Never fabricate printer capabilities or report a failed print job as successful.
- No real print job or protocol registration is run by automated tests.

## Review Focus

- Malformed launch URIs, expiry, ticket replay, and concurrent ticket exchange must never create more than one session; test in Tasks 2 and 7.
- Missing, wrong, wildcard, or browser-preflight Origin/method/header values must not read or mutate API resources; test in Task 2 for exchange and Task 6 for API/CORS.
- Hostile/invalid image files, huge dimensions, unsupported formats, and cancellation must not expose paths or exhaust memory; test in Tasks 4 and 5.
- Unknown printers, paper sizes, or driver options must fail visibly and must not reach the print adapter; test in Tasks 3 and 5.
- Driver exceptions, cancellation races, and process shutdown must preserve an honest terminal job state and log; test in Task 5.

---

### Task 2: Secure handoff and session lifecycle

**Files:**
- Create: `services/print-agent/src/photomaster_print/security.py`
- Create: `services/print-agent/tests/test_security.py`

**Interfaces:**
- `HandoffStore.create(now: float) -> str` returns a cryptographically random one-use ticket. The protocol launcher separately echoes the already-validated browser launch state unchanged into the return fragment.
- `HandoffStore.exchange(ticket: str, origin: str, now: float) -> SessionResponse` atomically consumes a valid, unexpired ticket and creates an in-memory session token or raises `AgentError`.
- `HandoffStore.validate_session(token: str, now: float) -> bool` rejects missing, incorrect, or expired tokens.
- `SessionResponse` serializes to exactly `{sessionToken: string, expiresAt: ISO-8601 string}`.
- Ticket TTL is 60 seconds; session TTL is 30 minutes. The exact allowed production origin is `https://photomaster.example`.
- Origin mismatch returns HTTP 403 `ORIGIN_NOT_ALLOWED`; invalid, expired, and replayed tickets return HTTP 401 with `HANDOFF_INVALID`, `HANDOFF_EXPIRED`, and `HANDOFF_REUSED`, respectively.
- Expired/reused ticket classifications apply only while the ticket record is retained through ticket expiry plus the 60-second replay/expired-response window. At or after pruning, exchanges return `HANDOFF_INVALID`, including for previously expired or consumed tickets.

- [ ] **Step 1: Write failing tests** for `ORIGIN_NOT_ALLOWED`, invalid/expired/reused tickets, atomic one-use exchange, random tokens, expiry, and constant-time token validation behavior.
- [ ] **Step 2: Run** `Set-Location services\print-agent; $env:PYTHONPATH = "src"; python -m unittest discover -s tests -p "test_security.py" -v`; confirm expected failures.
- [ ] **Step 3: Implement** one-use tickets and in-memory sessions under a lock, using `secrets` randomness, `hmac.compare_digest`, the exact TTLs above, and one-time atomic ticket consumption.
- [ ] **Step 4: Run security tests**; confirm a replay or concurrent exchange cannot issue a second session and expired credentials are rejected.
