# Print Agent Vertical Slice Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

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

### Task 1: Package foundation and shared contracts

**Files:**
- Modify: `services/print-agent/pyproject.toml`
- Modify: `services/print-agent/README.md`
- Modify: `services/print-agent/src/photomaster_print/__init__.py`
- Create: `services/print-agent/src/photomaster_print/errors.py`
- Create: `services/print-agent/src/photomaster_print/models.py`
- Test: `services/print-agent/tests/test_models.py`

**Interfaces:**
- Produces typed dataclasses/enums for `ImageMetadata`, `PrintSettings`, `PrinterSummary`, `PaperSizeOption`, `PrinterCapabilities`, `PreviewResult`, `Profile`, `PrintPreset`, `PrintJob`, and `PrintLogEntry`, with JSON serialization matching the exact TypeScript fields and enum spellings.
- Produces `SessionResponse(session_token: str, expires_at: datetime)` with the API's exact camel-case JSON serialization.
- Produces structured `AgentError(code: str, message: str, status: int)` for API translation.

- [ ] **Step 1: Write failing contract tests** for exact JSON shapes, nullable values, enum values, and structured API errors.
- [ ] **Step 2: Run** `Set-Location services\print-agent; $env:PYTHONPATH = "src"; python -m unittest discover -s tests -p "test_models.py" -v`; expect failures because shared contracts do not exist.
- [ ] **Step 3: Add package dependencies**: `fastapi`, `uvicorn`, and `Pillow`; add `pywin32` as a Windows-only dependency and `httpx` as a test extra. Keep Python `>=3.10`.
- [ ] **Step 4: Implement only the model and error types** needed by the tests; preserve optional/nullable contract fields exactly.
- [ ] **Step 5: Run** `Set-Location services\print-agent; $env:PYTHONPATH = "src"; python -m unittest discover -s tests -v`; expect all current package/model tests to pass.
- [ ] **Step 6: Document installation and the planned explicit CLI entry points** without claiming printer support before later tasks implement it.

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

### Task 3: Local persistence and Windows printer adapter

**Files:**
- Create: `services/print-agent/src/photomaster_print/storage.py`
- Create: `services/print-agent/src/photomaster_print/printers/base.py`
- Create: `services/print-agent/src/photomaster_print/printers/windows.py`
- Create: `services/print-agent/src/photomaster_print/printers/__init__.py`
- Create: `services/print-agent/tests/test_storage.py`
- Create: `services/print-agent/tests/test_printers.py`

**Interfaces:**
- `PrinterAdapter.list_printers() -> list[PrinterSummary]`
- `PrinterAdapter.get_capabilities(printer_name: str) -> PrinterCapabilities`
- `PrinterAdapter.get_settings(printer_name: str) -> PrintSettings`
- `PrinterAdapter.apply_settings(printer_name: str, settings: PrintSettings) -> None`
- `PrinterService.list_printers() -> list[PrinterSummary]`
- `PrinterService.get_capabilities(printer_name: str) -> PrinterCapabilities`
- `PrinterService.get_settings(printer_name: str) -> PrintSettings`
- `PrinterService.save_settings(printer_name: str, settings: PrintSettings) -> None`; validate the exact printer, selected paper geometry, media, quality, borderless, and driver-only color ownership before persistence/apply.
- `StateStore.get_settings(printer_name: str) -> PrintSettings | None`, `save_settings(printer_name: str, settings: PrintSettings) -> None`, `add_print_log(entry: PrintLogEntry) -> None`, and `list_print_logs() -> list[PrintLogEntry]` persist settings and terminal logs in SQLite under `%LOCALAPPDATA%\\PhotoMaster\\PrintAgent`; tests inject a temporary path.
- `WindowsPrinterAdapter` implements the interface with `win32print`; tests use an injected fake adapter and do not require a physical printer.

- [ ] **Step 1: Write failing tests** for SQLite persistence, absent initial state, settings round-trip, log order, unknown printer rejection, and capability validation before `apply_settings`.
- [ ] **Step 2: Run** `Set-Location services\print-agent; $env:PYTHONPATH = "src"; python -m unittest discover -s tests -p "test_storage.py" -v; python -m unittest discover -s tests -p "test_printers.py" -v`; confirm failures.
- [ ] **Step 3: Implement** the SQLite store with schema initialization and parameterized queries under `%LOCALAPPDATA%\\PhotoMaster\\PrintAgent\\state.sqlite3`; keep image paths and credentials out of persistent storage.
- [ ] **Step 4: Implement** Windows printer enumeration and driver-reported paper/media/quality/resolution capabilities. Report unknown dimensions as `null`; do not invent unsupported options.
- [ ] **Step 5: Implement** validated settings read/write. Default to an installed default printer and driver-managed color; reject unsupported printer, paper, media, quality, borderless, or color-owner settings.
- [ ] **Step 6: Run storage and printer tests**; run Windows-only adapter tests only when a Windows printer environment is available and mark them skipped with an explicit reason otherwise.

### Task 4: Local image selection, metadata, and full-paper preview

**Files:**
- Create: `services/print-agent/src/photomaster_print/images.py`
- Create: `services/print-agent/src/photomaster_print/imaging/preview.py`
- Create: `services/print-agent/src/photomaster_print/imaging/__init__.py`
- Create: `services/print-agent/tests/test_images.py`
- Create: `services/print-agent/tests/test_preview.py`

**Interfaces:**
- `ImageStore.open_image(path: Path) -> ImageMetadata` validates format/limits and returns an opaque process-local ID. Reject files over 100 MiB or images over 100 megapixels.
- `ImageStore.get_metadata(image_id: str) -> ImageMetadata` exposes metadata only.
- `ImageStore.get_local_path(image_id: str) -> Path` is an internal-only method for preview/print adapters and is never serialized by an API route.
- `compose_print_page(image: Image.Image, settings: PrintSettings, dpi: tuple[int, int]) -> Image.Image` is the shared physical-size layout function used by preview and GDI submission.
- `PreviewRenderer.render(image_id: str, settings: PrintSettings, soft_proof: bool) -> PreviewResult` returns a base64 PNG full-sheet preview downsampled to at most 1600 px on its longest edge, PPI, warnings, settings revision, and `softProofApplied: false`.
- `FileDialog.open_image() -> Path | None` is injected; production uses a native Tk file picker.
- `settingsRevision` is SHA-256 of canonical JSON for the settings; `ppi` is the minimum effective source-image PPI after the selected fit/crop placement.

- [ ] **Step 1: Write failing tests** for JPEG/PNG/TIFF metadata, embedded-or-missing profile metadata without color conversion, cancellation, unsupported/invalid files, path non-disclosure, dimension/byte limits, and expired/unknown image IDs.
- [ ] **Step 2: Run** `Set-Location services\print-agent; $env:PYTHONPATH = "src"; python -m unittest discover -s tests -p "test_images.py" -v`; confirm expected failures.
- [ ] **Step 3: Implement** the image ID store and injected dialog; support JPEG, PNG, TIFF 8/16-bit only, cap file size and total pixel count, apply EXIF orientation, and keep source bytes on disk.
- [ ] **Step 4: Write failing layout tests** for fit, fill/crop, stretch, rotated paper dimensions, exact physical dimensions, PPI, and warning fields.
- [ ] **Step 5: Implement** `compose_print_page` once for both preview and printing; downsample only the preview. Do not claim ICC soft proof: set `softProofApplied` false and return a clear warning when `soft_proof` is true.
- [ ] **Step 6: Run image and preview tests**; assert no serialized metadata contains local paths or source image bytes.

### Task 5: Asynchronous GDI jobs, cancellation, and logs

**Files:**
- Create: `services/print-agent/src/photomaster_print/jobs.py`
- Create: `services/print-agent/src/photomaster_print/printers/gdi.py`
- Create: `services/print-agent/tests/test_jobs.py`
- Create: `services/print-agent/tests/test_gdi.py`

**Interfaces:**
- `JobService.create(image_id: str, settings: PrintSettings) -> PrintJob`
- `JobService.get(job_id: str) -> PrintJob`
- `JobService.cancel(job_id: str) -> PrintJob`
- `PrintAdapter.get_resolution(settings: PrintSettings) -> tuple[int, int]` returns the selected printer DC's actual horizontal and vertical DPI after applying driver settings.
- `PrintAdapter.submit(page: Image.Image, settings: PrintSettings, progress: Callable[[int], None], cancelled: Event) -> None`; the page comes from the shared `compose_print_page` function at the resolution returned by `get_resolution`.
- Job state is `queued | printing | completed | failed | cancelled`; all failures carry a user-readable `errorMessage`.
- Permit one queued/printing job at a time; a new request while active returns HTTP 409 `JOB_ALREADY_ACTIVE`. Job state is in memory; terminal log metadata persists.

- [ ] **Step 1: Write failing tests** for valid queued submission, progress/terminal transitions, invalid settings not reaching the adapter, driver exception to `failed`, cancellation before and during submission, concurrent job limit, and terminal log persistence.
- [ ] **Step 2: Run** `Set-Location services\print-agent; $env:PYTHONPATH = "src"; python -m unittest discover -s tests -p "test_jobs.py" -v`; confirm failures.
- [ ] **Step 3: Implement** a bounded background worker and in-memory job registry; create one worker per permitted active job and return immediately with `queued`.
- [ ] **Step 4: Implement** Windows GDI submission with `win32print`/`win32ui` and Pillow `ImageWin`; apply validated orientation, paper, fit/crop placement, and selected driver settings. Use the Windows abort mechanism where available; if cancellation is not available after submission, report `canCancel: false`.
- [ ] **Step 5: Expose** job methods for later API wiring. Persist only terminal log metadata, never image bytes or session credentials.
- [ ] **Step 6: Run fake-adapter job tests** and mark real-printer tests Windows/hardware-gated; no test may print to a physical device.

### Task 6: Page-facing API routes and contract tests

**Files:**
- Create: `services/print-agent/src/photomaster_print/api/__init__.py`
- Create: `services/print-agent/src/photomaster_print/api/app.py`
- Create: `services/print-agent/src/photomaster_print/api/routes.py`
- Create: `services/print-agent/src/photomaster_print/application.py`
- Create: `services/print-agent/tests/test_api.py`

**Interfaces:**
- `AgentApplication` is a dataclass containing `state_store: StateStore`, `printers: PrinterService`, `images: ImageStore`, `previews: PreviewRenderer`, `jobs: JobService`, and `file_dialog: FileDialog`; routes depend on this object, not platform modules.
- `create_app(application: AgentApplication, handoffs: HandoffStore, allowed_origin: str = "https://photomaster.example") -> FastAPI`.
- Implement `POST /api/session/exchange`, `GET /api/health`, `POST /api/dialogs/open-image`, `GET /api/images/{id}`, `POST /api/images/{id}/preview`, printers/capabilities/settings GET+PUT, `GET /api/profiles` and `GET /api/presets` (empty lists), jobs create/get/cancel, and print-log GET.
- `POST /api/profiles` and `POST /api/presets` return structured HTTP 501 errors. All API routes except session exchange require a valid session token and exact `Origin`; `OPTIONS` is handled only as exact CORS metadata and never calls application methods.

- [ ] **Step 1: Write failing route tests** for every endpoint invoked during UI connection and printing, exact payload shapes, path encoding, 204/empty-list responses, malformed bodies, structured 501s, wrong/missing session tokens, missing/wrong Origin, and valid/invalid preflight method/header values.
- [ ] **Step 2: Run** `Set-Location services\print-agent; $env:PYTHONPATH = "src"; python -m unittest discover -s tests -p "test_api.py" -v`; confirm expected failures.
- [ ] **Step 3: Implement** `AgentApplication` composition and route handlers using the exact response types in `.design/docs/PHOTO_PRINT_SPEC.md` §§7.3–7.5. Route errors use `{ "error": { "code": "...", "message": "..." } }`.
- [ ] **Step 4: Add exact-origin CORS and token auth** so missing/wrong origin or credentials cannot access services; allow only GET/POST/PUT and Content-Type/X-Session-Token; preflight never calls application methods.
- [ ] **Step 5: Run API tests** with injected fakes; verify response bodies contain no local paths, handoff tickets, or session tokens except the one-time exchange response.

### Task 7: Agent CLI, protocol registration, and end-to-end validation

**Files:**
- Create: `services/print-agent/src/photomaster_print/__main__.py`
- Create: `services/print-agent/src/photomaster_print/cli.py`
- Create: `services/print-agent/src/photomaster_print/protocol.py`
- Modify: `services/print-agent/pyproject.toml`
- Modify: `services/print-agent/README.md`
- Create: `services/print-agent/tests/test_protocol.py`
- Create: `services/print-agent/tests/test_cli.py`

**Interfaces:**
- `python -m photomaster_print install-protocol` and `uninstall-protocol` explicitly modify only the current user's `HKCU\\Software\\Classes\\photomaster-print` registration.
- `python -m photomaster_print --launch-uri <uri>` validates exactly the registered protocol's scheme/host/query, starts the API, creates one handoff ticket, then opens the exact canonical return URL with the port/ticket/original-state fragment.
- `python -m photomaster_print serve` starts the API without issuing a handoff for diagnostics; it displays the local port and exact allowed origin, never a session token.
- Protocol handler accepts only `photomaster-print://connect`, exact public return URL, one 64-hex state, and no extra or duplicate parameters.
- Installed console entry point: `photomaster-print = photomaster_print.cli:main`.

- [ ] **Step 1: Write failing tests** for exact command parsing, URI validation, duplicate/extra parameter rejection, per-user registration command generation, safe unregister behavior, and no registry access on import/normal tests.
- [ ] **Step 2: Run** `Set-Location services\print-agent; $env:PYTHONPATH = "src"; python -m unittest discover -s tests -p "test_protocol.py" -v`; confirm failures.
- [ ] **Step 3: Implement** explicit per-user registration/unregistration using `winreg`; refuse to remove a registration not owned by this package. Normal startup does not register or unregister.
- [ ] **Step 4: Implement** the URI launch flow: validate, start server on loopback ephemeral port, create a one-use ticket, echo the protocol launch state unchanged in the return fragment, and open the canonical URL. Shutdown invalidates tickets and stops the server.
- [ ] **Step 5: Document** dependency installation, CLI commands, local app-data location, supported formats, limitations, and a manual Windows 10/11 test checklist. State that production UI launch requires the canonical public origin.
- [ ] **Step 6: Run** `Set-Location services\print-agent; $env:PYTHONPATH = "src"; python -m unittest discover -s tests -v`, then from the repository root run `corepack pnpm exec tsx --test apps/web/tests/core/print-agent.test.ts apps/web/tests/core/print-api.test.ts` and `corepack pnpm exec playwright test apps/web/tests/e2e/print-studio.spec.ts`. Do not run UI commands that download a browser.
- [ ] **Step 7: Validate** development `serve` and API health with the injected test client; do not register the protocol or submit an actual print job as part of this plan.

## Deferred and hardware-dependent acceptance

- ICC/profile import, real soft proof, gamut warnings, monitor profiles, saved presets, test targets, PyInstaller packaging, and native desktop shell remain out of scope.
- Generic driver adapter tests can run against fakes. A real Windows printer discovery and GDI smoke test must be run manually with an available virtual or physical printer before claiming hardware acceptance.
- The existing UI uses the canonical public origin and the API's production-origin policy is exact. Local UI-to-agent integration should use the existing fake loopback tests unless a deliberate development-origin feature is designed separately.
