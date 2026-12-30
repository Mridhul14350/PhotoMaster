# Photo Print Studio: Feature and Technical Specification

Version: 0.1 (draft)
Date: December 29, 2026
Status: Initial spec, pending open questions in Section 15

---

## 1. Overview

Photo Print Studio is a Windows desktop application for printing high-quality photos at home. It uses a web-based user interface served by a local Python backend. Color-critical work (ICC conversion and soft-proofing) happens in Python. Ink-level printing is handled by the printer manufacturer's driver.

The app uses a **hybrid printing approach**:

- **Python handles the image:** loads the file, converts colors with the paper's ICC profile, soft-proofs, and scales to exact print size.
- **The vendor driver handles the ink:** receives the image with the vendor's photo settings (media type, quality, borderless) and performs final color-to-ink conversion.

---

## 2. Locked Decisions

| # | Decision | Notes |
|---|----------|-------|
| D1 | Windows only for the first release | No Linux support in v1. Linux is a future milestone. |
| D2 | UI is a web page that talks to a Python backend | No separate desktop UI toolkit. |
| D3 | Printing uses the hybrid approach | Python prepares the image; vendor driver applies ink settings. |
| D4 | Browser printing (`window.print()`) is not used for photos | Browser printing is not color-accurate. |

---

## 3. Goals and Non-Goals

### Goals
- Print photos at home with color that closely matches the screen, using the paper's ICC profile.
- Give the user precise control over scaling, cropping, and placement.
- Provide soft-proof preview so the user can see the expected print result before printing.
- Support multiple installed printers and common photo paper types.
- Ship as a single Windows executable.

### Non-Goals (v1)
- Linux or macOS support.
- CMYK, PDF/X, bleed, or crop-mark output for commercial printers (planned as a later module).
- Photo editing (exposure, curves, retouching). Users edit in other tools first.
- Cloud features, accounts, or online ordering.
- Mobile support.

---

## 4. Users and Use Cases

**Primary user:** a photographer or hobbyist who prints photos on a home inkjet printer.

**Use cases:**

1. Select a photo, choose a printer and paper profile, preview the result, and print.
2. Print a test strip or color test target to check a new paper or profile.
3. Print the same image at several sizes (for example, 4x6, 8x10, and 13x19 inches).
4. Save print presets (printer, paper, profile, intent, size) for reuse.
5. Check which installed printers and drivers are available, and what photo settings they support.

---

## 5. Functional Requirements

### 5.1 Image Import
- **FR-01:** The user can open image files through a native Windows file dialog.
- **FR-02:** Supported input formats in v1: JPEG, PNG, TIFF (8-bit and 16-bit), and common RAW formats only if decoding is added in a later milestone.
- **FR-03:** The backend reads embedded ICC profiles. If none is present, it assumes sRGB and shows a warning.
- **FR-04:** The backend shows image metadata: pixel dimensions, color mode, bit depth, and embedded profile name.

### 5.2 Color Management
- **FR-10:** The user can select an output ICC profile (paper and printer combination) from a list.
- **FR-11:** The user can import new ICC profiles from disk.
- **FR-12:** The user can choose a rendering intent: perceptual, relative colorimetric, saturation, or absolute colorimetric. Default: relative colorimetric with black point compensation, subject to testing.
- **FR-13:** Soft-proof mode simulates the selected output profile on the screen preview.
- **FR-14:** Out-of-gamut warning highlights pixels that cannot be reproduced on the selected output profile.
- **FR-15:** The app uses the monitor ICC profile (when available) to render the preview correctly. The monitor profile can also be set manually.
- **FR-16:** Preview images are always returned to the browser in sRGB, so browser color handling is consistent.

### 5.3 Layout and Sizing
- **FR-20:** The user selects a target print size in inches or millimeters.
- **FR-21:** The user can choose fit modes: fit (letterbox), fill (crop), or stretch (warn if aspect ratio changes).
- **FR-22:** The user can crop and adjust placement visually in the browser. The backend returns the final crop coordinates.
- **FR-23:** The app warns when the image resolution is below 240 ppi at the chosen print size (guideline, adjustable).
- **FR-24:** Borderless printing is offered only when the selected printer and paper support it.

### 5.4 Printers and Driver Settings
- **FR-30:** The app lists all installed Windows printers.
- **FR-31:** For each printer, the app reads available driver capabilities where possible: paper sizes, media types, quality levels, and borderless support.
- **FR-32:** The user can select media type and print quality from the vendor driver's options.
- **FR-33:** The app saves the last-used driver settings per printer.
- **FR-34:** If a printer's capabilities cannot be read, the app falls back to the driver's default settings and shows a warning.

### 5.5 Preview
- **FR-40:** The app shows a preview of the image placed on the selected paper size, with the soft-proof applied.
- **FR-41:** The preview updates within 2 seconds for a 24-megapixel image on a mid-range PC (target, see NF-01).

### 5.6 Printing
- **FR-50:** The user can print a single image or a batch of images.
- **FR-51:** Print jobs run in the background. The UI shows progress, and the user can cancel a job.
- **FR-52:** The app supports a test print mode that prints a color test target (grayscale ramp, primaries, skin tones, and a text label with settings).
- **FR-53:** The app records each print job (time, printer, paper, profile, intent, settings, image name) in a local log.
- **FR-54:** The app warns before printing if the selected paper and printer settings do not match the chosen ICC profile.

### 5.7 Presets and Settings
- **FR-60:** The user can save and load presets containing printer, paper, profile, intent, size, and driver settings.
- **FR-61:** App settings (default folders, default profile, monitor profile, log location) persist between sessions.

---

## 6. Non-Functional Requirements

| ID | Category | Requirement |
|----|----------|-------------|
| NF-01 | Performance | Preview renders within 2 s for a 24 MP image (target hardware: 4-core CPU, 16 GB RAM). |
| NF-02 | Performance | UI stays responsive during rendering and printing (no blocking calls on the UI thread). |
| NF-03 | Reliability | A failed print job reports a clear error and does not crash the app. |
| NF-04 | Security | The local API listens only on `127.0.0.1`, uses a random port per session, and requires a session token on every request. |
| NF-05 | Privacy | No images or print logs leave the computer. No telemetry in v1. |
| NF-06 | Usability | A first-time user can print one photo within 5 minutes using the default preset. |
| NF-07 | Maintainability | Backend modules are separated: image, color, printer, print job, API. Each can be tested without the UI. |
| NF-08 | Packaging | Ships as a single Windows folder or `.exe` built with PyInstaller. No Python install required for end users. |
| NF-09 | Accessibility | UI controls are keyboard reachable and have labels. Preview does not rely on color alone for warnings. |

---

## 7. Architecture

### 7.1 Components

```
+--------------------------------------------------+
|  Native window (pywebview, WebView2)             |
|  +--------------------------------------------+  |
|  |  Web UI (HTML / JS)                        |  |
|  |  - Image viewer and crop                   |  |
|  |  - Controls (profile, intent, size, etc.)  |  |
|  +-------------------|------------------------+  |
+----------------------|---------------------------+
                       | HTTP (127.0.0.1, session token)
+----------------------|---------------------------+
|  Python backend (FastAPI + uvicorn)              |
|  +---------+  +---------+  +------------------+ |
|  | image   |  | color   |  | printer          | |
|  | module  |  | module  |  | module (pywin32) | |
|  | (Pillow)|  | (ImageCms)| |                  | |
|  +---------+  +---------+  +------------------+ |
|  +---------------------+  +-------------------+  |
|  | print job runner    |  | settings / logs   |  |
|  | (background thread) |  | (local JSON/SQLite)| |
|  +---------------------+  +-------------------+  |
+--------------------------------------------------+
                       |
             Windows printing system
             (GDI, vendor printer driver)
```

### 7.2 Backend Modules

| Module | Responsibility |
|--------|----------------|
| `api` | FastAPI routes, request validation, session token check |
| `images` | Loading, metadata, resizing, crop, placement |
| `color` | ICC profile loading, conversion, soft-proof, gamut warning, rendering intents |
| `printers` | Enumerate printers, read DEVMODE, store driver settings |
| `printing` | Build the GDI print pipeline, run jobs in threads, track progress and cancel |
| `testtarget` | Generate color test target images |
| `presets` | Save and load presets |
| `logs` | Local print log |
| `app` | Start backend, start window, handle shutdown |

### 7.3 API Endpoints (v1)

All endpoints below require the header `X-Session-Token`, except the one-time
`POST /api/session/exchange` bootstrap endpoint. The Local API listens only on
`127.0.0.1` at its randomly selected session port.

| Method | Path | Purpose |
|--------|------|---------|
| POST | `/api/session/exchange` | Exchange a single-use launch handoff for a session token; the only unauthenticated API endpoint |
| GET | `/api/health` | Backend status check |
| POST | `/api/dialogs/open-image` | Open native file dialog; returns image ID (metadata is read from `/api/images/{id}`) |
| GET | `/api/images/{id}` | Image metadata |
| POST | `/api/images/{id}/preview` | Render soft-proof preview (returns sRGB image) |
| GET | `/api/printers` | List installed printers |
| GET | `/api/printers/{name}/capabilities` | Driver capabilities |
| GET | `/api/printers/{name}/settings` | Saved driver settings |
| PUT | `/api/printers/{name}/settings` | Save driver settings |
| GET | `/api/profiles` | List ICC profiles |
| POST | `/api/profiles` | Import an ICC profile |
| POST | `/api/print/jobs` | Create print job |
| GET | `/api/print/jobs/{id}` | Job status and progress |
| POST | `/api/print/jobs/{id}/cancel` | Cancel job |
| POST | `/api/print/test-target` | Create test print job |
| GET | `/api/presets` | List presets |
| POST | `/api/presets` | Save preset |
| GET | `/api/settings` | App settings |
| PUT | `/api/settings` | Update app settings |
| GET | `/api/logs/prints` | Print log entries |

### 7.4 Public-page launch and session exchange

The public Print Studio connection is initiated only by the user's `Open Print
Agent` action. The page must not launch the protocol automatically, scan ports,
or make Local API requests before that action.

1. The page opens the registered Windows protocol URL
   `photomaster-print://connect?return=<encoded-public-print-studio-url>`.
   The `return` value is the canonical
   `https://photomaster.example/print-studio/` URL, derived from the website's
   configured/canonical origin (`SITE_URL`), without a fragment.
2. The agent starts or resumes its Local API on `127.0.0.1:<port>` and opens the
   return URL with the fragment
   `#port=<decimal-port>&handoff=<opaque-ticket>`. The port is a decimal TCP
   port in the range 1–65535. The fragment is not sent with the page request.
3. Before any exchange request, the page reads the fragment values into
   transient memory and immediately removes the fragment from the address bar
   and browser history with a history replacement. It accepts exactly one
   decimal `port` and one non-empty `handoff`; malformed or duplicate values
   are rejected without a Local API request.
4. The page sends exactly one exchange request to
   `http://127.0.0.1:<port>/api/session/exchange`. It does not derive a host
   from the fragment or probe any other port or address.
5. On success, the page holds the returned session token in memory only and
   sends it in `X-Session-Token` on every protected Local API request. It never
   places the handoff or session token in another URL, browser history,
   persistent browser storage, cookies, analytics, or console output.

The handoff ticket is opaque, expires 60 seconds after creation, is single-use,
and is not the API session token. The exchange request is:

```http
POST /api/session/exchange HTTP/1.1
Origin: https://photomaster.example
Content-Type: application/json

{"handoff":"<single-use-ticket>"}
```

The agent must accept only the exact allowed public origin
`https://photomaster.example`; wildcard origins, subdomains, and other schemes
are not allowed. The browser supplies the `Origin` header. The agent rejects a
missing or non-matching origin and must not issue a session token for it.
Successful exchange returns HTTP 200 and exactly:

```json
{"sessionToken":"<token>","expiresAt":"<ISO-8601 timestamp>"}
```

`expiresAt` is the session token's expiration time, not the handoff ticket's
expiration. A token must not be returned in a redirect or URL. Exchange
failures use a non-2xx response with this JSON shape:

```json
{"error":{"code":"HANDOFF_EXPIRED","message":"The handoff ticket has expired."}}
```

The `code` is exactly one of `HANDOFF_EXPIRED`, `HANDOFF_REUSED`, or
`HANDOFF_INVALID`, for an expired, already-used, or invalid ticket,
respectively, while the ticket record is retained. The agent retains each
ticket through its 60-second lifetime and the following 60-second
replay/expired-response window. At or after the pruning boundary
(`ticket expiry + 60 seconds`), further exchanges return `HANDOFF_INVALID`,
including for previously expired or consumed tickets. These errors do not
include a session token. A rejected origin returns HTTP 403 with code
`ORIGIN_NOT_ALLOWED`; an invalid, expired, or reused ticket returns HTTP 401.
Ticket validation and consumption must be atomic so concurrent or repeated
exchanges cannot succeed more than once.

For browser CORS, the agent returns `Access-Control-Allow-Origin:
https://photomaster.example` (never `*`) and `Vary: Origin` only for that exact
origin. It allows the required `OPTIONS` preflight and the API methods in
Section 7.3 (`GET`, `POST`, and `PUT`), and the request headers `Content-Type`
and `X-Session-Token`. It does not allow credentials, cookies, or any other
origin. The exchange request itself uses the handoff in its JSON body and does
not send `X-Session-Token`; all other API requests require that header. An
`OPTIONS` preflight is CORS metadata handling only, not an API operation: it
cannot return resource data or cause state changes and is answered only for the
exact allowed origin and requested method/headers.

The page exchanges the handoff only with this loopback agent. It sends neither
the handoff nor the resulting session token to the hosted PhotoMaster site or
any third party. Photos, profiles, and print logs are likewise kept on the
user's computer and are not uploaded to hosted services.

### 7.5 Public-page Local API payloads

These are the page-facing JSON contracts. Object keys and enum values shown
below are exact; nullable and optional fields are called out explicitly.
Unless a route says otherwise, requests and responses use JSON. All requests
target the established `http://127.0.0.1:<port>` base URL and carry
`X-Session-Token`.

The page's shared option and print-settings shapes are:

```ts
type PrintOption = { id: string; label: string };

type PrintSettings = {
  printerName: string;
  paperSizeId: string;
  widthMm: number;
  heightMm: number;
  fitMode: "fit" | "fill" | "stretch";
  mediaTypeId: string;
  qualityId: string;
  borderless: boolean;
  profileId: string | null;
  renderingIntent:
    | "perceptual"
    | "relative_colorimetric"
    | "saturation"
    | "absolute_colorimetric";
  colorOwner: "app" | "driver";
};
```

The image-selection request has no JSON body. On cancellation,
`POST /api/dialogs/open-image` returns HTTP 204 and no body. On selection it
returns `{"id":"<image-id>"}`; the page then calls
`GET /api/images/{id}` for the metadata:

```ts
type ImageMetadata = {
  id: string;
  fileName: string;
  widthPx: number;
  heightPx: number;
  colorMode: string;
  bitDepth: number;
  embeddedProfileName: string | null;
};
```

No local filesystem path or image bytes are returned to the browser. The
preview request to `POST /api/images/{id}/preview` has a `PrintSettings` JSON
body and returns:

```ts
type PreviewResult = {
  previewDataUrl: string;
  ppi: number;
  gamutWarnings: string[];
  warnings: string[];
  settingsRevision: string;
};
```

`previewDataUrl` contains a downsampled sRGB preview as a data URL. `ppi` is
the calculated pixels-per-inch value. `gamutWarnings` contains gamut-specific
warnings, and `warnings` contains other preview/settings warnings. The opaque
`settingsRevision` identifies the settings used for this preview; clients
compare it with the current revision and must not treat a stale preview as
current.

`GET /api/printers` returns `PrinterSummary[]`;
`GET /api/printers/{name}/capabilities` returns `PrinterCapabilities`;
`GET /api/printers/{name}/settings` returns `PrintSettings`; and
`PUT /api/printers/{name}/settings` accepts a `PrintSettings` JSON body and
returns HTTP 204 with no body. Printer names in path segments are URL-encoded.

```ts
type PrinterSummary = { name: string; isDefault: boolean };
type PrinterCapabilities = {
  paperSizes: PrintOption[];
  mediaTypes: PrintOption[];
  qualityLevels: PrintOption[];
  supportsBorderless: boolean;
  colorOwners: ("app" | "driver")[];
};
```

`GET /api/profiles` returns `Profile[]`. `POST /api/profiles` accepts
`multipart/form-data` with the uploaded local profile in the `file` field and
returns the created `Profile`. This import is sent only to the loopback agent.
`GET /api/presets` returns `PrintPreset[]`; `POST /api/presets` accepts
`{"name":"<preset-name>","settings":<PrintSettings>}` and returns the saved
`PrintPreset`.

```ts
type Profile = {
  id: string;
  name: string;
  printerName: string | null;
  paperName: string | null;
};
type PrintPreset = { id: string; name: string; settings: PrintSettings };
```

`POST /api/print/jobs` accepts
`{"imageId":"<image-id>","settings":<PrintSettings>}` and returns a
`PrintJob`. `GET /api/print/jobs/{id}` and
`POST /api/print/jobs/{id}/cancel` return the updated `PrintJob`; the cancel
request has no JSON body. Job IDs and printer names in path segments are
URL-encoded.

```ts
type PrintJob = {
  id: string;
  status: "queued" | "printing" | "completed" | "failed" | "cancelled";
  progressPercent: number;
  canCancel: boolean;
  errorMessage?: string;
};
```

`GET /api/logs/prints` returns `PrintLogEntry[]`:

```ts
type PrintLogEntry = {
  timestamp: string;
  imageFileName: string;
  printerName: string;
  paperName: string;
  profileName: string | null;
  jobStatus: PrintJob["status"];
};
```

The page reads image metadata, previews, printer and profile data, presets, job
state, and print logs only from the Local API. It does not upload photos or
print logs to PhotoMaster's hosted site or any third party.

---

## 8. Color Pipeline

### 8.1 Stages

1. **Load:** read pixels and the embedded ICC profile. Missing profile: assume sRGB.
2. **Working space:** convert to a working space (sRGB for v1).
3. **Soft-proof (preview only):** apply the output profile with proofing flags to simulate the print, then convert to sRGB for display.
4. **Print conversion:** convert from the working space to the output profile with the selected rendering intent. Output stays in the color space the driver expects (typically sRGB or the printer's profile, to be confirmed by testing).
5. **Scale and place:** resample to the exact print size at the target resolution.
6. **Send to driver:** pass the image to GDI with driver settings.

### 8.2 Color Ownership Rule (critical)

Only one component converts colors for any given print job. The setting must be decided and tested per printer and paper combination:

- **Option A (app-managed):** the app converts to the printer's ICC profile. The driver is set to **no color management** (or equivalent).
- **Option B (driver-managed):** the app converts to sRGB. The driver applies its own color conversion.

The app stores the chosen option per printer and paper profile. The printing module must warn if it detects a likely double conversion (for example, a printer profile selected with driver color management on).

### 8.3 Soft-Proof Accuracy

- The preview is an approximation. Accuracy depends on the monitor profile and on the output profile being correct.
- The preview is not a substitute for a test print. Test prints are part of the workflow.

---

## 9. Print Path (Windows)

- **Printer access:** `pywin32` (`win32print`) to enumerate printers and read or write DEVMODE structures.
- **Drawing:** `pywin32` (`win32ui`) to create a printer device context, and Pillow's `ImageWin` to draw the image onto it.
- **Driver settings:** media type, quality, borderless, paper size, and color management mode are set through DEVMODE fields. Field availability depends on the driver. The app reads the valid options at runtime and does not assume them.
- **Page setup:** the app sets margins and paper size to match the selected paper. Borderless printing requires driver and paper support.
- **Job control:** jobs run in a background thread. Cancel uses the printing API's abort call. Progress is reported per page or per batch item.

**Known risks in this area:** GDI printing can be slow for large images; driver-specific DEVMODE fields vary and are poorly documented for some models; not all printers expose color management options through the API. These must be validated with the real printers during milestone 4.

---

## 10. Technology Stack

| Layer | Technology | Purpose |
|-------|------------|---------|
| Native window | pywebview (WebView2 on Windows) | Hosts the web UI |
| Frontend | HTML, CSS, vanilla JS (or React / Vue if preferred) | UI |
| Backend API | FastAPI, uvicorn | Local HTTP API |
| Image processing | Pillow | Load, resize, crop, encode |
| Color management | Pillow `ImageCms` (LittleCMS2) | ICC conversion, soft-proof, intents |
| Printer access | pywin32 (`win32print`, `win32ui`) and Pillow `ImageWin` | Printer list, DEVMODE, GDI printing |
| Storage | JSON files (settings, presets); SQLite (print log) | Local persistence |
| Packaging | PyInstaller | Single Windows build |
| Testing | pytest | Unit and integration tests |

**Versions:** pin exact versions at project setup and record them in `requirements.txt`. Do not rely on versions listed here.

**Dependency check needed:** confirm that `ImageWin` and `win32ui` support the required bit depth and printer resolution in the chosen Pillow and pywin32 versions.

---

## 11. Packaging and Distribution

- **Build:** PyInstaller, one-folder mode first (easier to debug), then one-file if needed.
- **WebView2:** required by pywebview on Windows. Most Windows 10 (current) and Windows 11 installs have it. The installer must detect it and offer to install it if missing.
- **Code signing:** not required for personal use. Required for distribution to others to avoid SmartScreen warnings. Decision pending (Section 15).
- **Updates:** manual in v1. No auto-update.

---

## 12. Testing Plan

### 12.1 Unit Tests
- Image loading and metadata (JPEG, PNG, TIFF, missing ICC profile).
- ICC conversion round-trip accuracy with known test profiles.
- Crop and fit calculations for each size and fit mode.
- Resolution warning threshold.
- Preset and settings serialization.
- Session token validation on API routes.

### 12.2 Color Accuracy Tests
- Generate a color test target (grayscale ramp, primaries, skin tones, neutral patches).
- Print with the app and with the vendor software, using the same paper and settings.
- Measure with a colorimeter where available (Delta E 2000 comparison) or compare visually under 5000K lighting.
- Record results per printer, paper, and intent.

### 12.3 Print Path Tests
- Enumerate printers on a machine with virtual and physical printers.
- Print one image at each supported paper size.
- Cancel mid-job and verify the printer queue is clear.
- Simulate driver errors (offline printer, out of paper) and verify messages.

### 12.4 Acceptance Test Matrix

| Printer | Paper | Borderless | Color mode | Result |
|---------|-------|------------|------------|--------|
| (to be filled) | Glossy | Yes | App-managed | Pending |
| (to be filled) | Matte | No | Driver-managed | Pending |

### 12.5 UI Tests
- Open image, change profile and intent, preview, print test target, print photo.
- Keyboard-only navigation.

---

## 13. Milestones and Acceptance Criteria

| # | Milestone | Done when |
|---|-----------|-----------|
| M1 | Skeleton | Window opens, web UI calls `/api/health` with session token successfully. Backend stops cleanly when the window closes. |
| M2 | Image and color | Image opens; metadata displays; sRGB preview renders with a selected ICC profile; soft-proof and gamut warning work. |
| M3 | Printers | Installed printers list; capabilities shown for at least one real printer; settings save and reload. |
| M4 | Test print | Test target prints via GDI; output compared with vendor software; color ownership option decided and documented per printer. |
| M5 | Photo print | Single photo prints at exact size with correct placement, borderless where supported; job progress and cancel work. |
| M6 | Presets and log | Presets save and load; print log records each job. |
| M7 | Packaging | Single build runs on a clean Windows machine without Python installed. |
| M8 | Hardening | All unit tests pass; error paths tested; no crashes in 50 consecutive print jobs. |

---

## 14. Risks and Mitigations

| Risk | Impact | Mitigation |
|------|--------|------------|
| Double color conversion (app and driver both convert) | Wrong colors | Color ownership rule (8.2); per-printer test; warning in app |
| Driver DEVMODE options vary or are undocumented | Missing features or wrong settings | Read capabilities at runtime; fall back to driver defaults; test on real hardware |
| GDI printing slow for large images | Poor user experience | Resize before drawing; background thread; progress UI |
| pywebview / WebView2 not present on target machine | App fails to start | Installer check; clear error message |
| Preview color differs from print | User distrust | Test prints; clear note that preview is approximate |
| Local API abused by other software | Unauthorized access | Localhost binding; random port; session token |
| Large image memory use | Crashes | Downsample for preview; limit concurrent jobs; memory checks |

---

## 15. Open Questions

1. **Windows versions:** Windows 10 and 11, or Windows 11 only?
2. **Printers:** Which printer models are the first targets? (Needed for driver capability testing and color profiles.)
3. **Paper:** Which paper types will be used first? Are ICC profiles available for them?
4. **Build order:** Start with the skeleton and preview pipeline (M1 to M2), or with printing (M3 to M5) first?
5. **Distribution:** Personal use only, or distribution to others? (Affects code signing and installer work.)
6. **Color ownership:** Which option (app-managed or driver-managed) is preferred as the default? To be decided during M4.
7. **RAW support:** Required in v1, or later?

---

## 16. Out of Scope (Future Milestones)

- Linux support
- CMYK, PDF/X, bleed, and crop marks for commercial printers
- Commercial print shop upload integrations (APIs, hot folders)
- RAW decoding (unless added in a later milestone)
- Automatic updates
- Multi-user or networked use

---

## 17. Glossary

| Term | Meaning |
|------|---------|
| ICC profile | A file describing how a device (monitor, printer, paper) reproduces color |
| Soft-proof | A screen preview that simulates how an image will look when printed on a specific output profile |
| Rendering intent | Rule for handling colors outside the output profile's range |
| Gamut | The range of colors a device can reproduce |
| DEVMODE | Windows structure holding printer driver settings |
| GDI | Windows Graphics Device Interface, used to draw to printers |
| Borderless | Printing edge-to-edge without margins |
| ppi | Pixels per inch; used for print resolution guidelines |
| Delta E 2000 | Standard metric for measuring color difference |
| WebView2 | Microsoft's embedded browser engine used by pywebview on Windows |

---

## 18. References

- Pillow ImageCms: https://pillow.readthedocs.io/en/stable/reference/ImageCms.html
- LittleCMS: https://www.littlecms.com
- Qt for Python QPrinter (for reference on print concepts): https://doc.qt.io/qtforpython-6.5/PySide6/QtPrintSupport/QPrinter.html
- pywin32: https://github.com/mhammond/pywin32
- pywebview: https://pywebview.flowrl.com
- FastAPI: https://fastapi.tiangolo.com
- PyInstaller: https://pyinstaller.org
- ICC specifications: https://www.color.org
- Microsoft WebView2: https://developer.microsoft.com/microsoft-edge/webview2
- Microsoft GDI printing documentation (Microsoft Learn)

---

## 19. Change Log

| Version | Date | Change |
|---------|------|--------|
| 0.1 | 2026-12-29 | Initial draft from decisions D1 to D4 |
