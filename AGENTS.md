# PhotoMaster agent instructions

The website and its photo logic live under `apps/web/`. Node CLI/MCP adapters live under `tools/node-tools/` and currently import the deterministic photo core from `apps/web/src/core/`; browser Canvas and Node Sharp are rendering adapters. Read [docs/agent-guide.md](docs/agent-guide.md) for CLI, MCP, project schema, size presets, original-photo policy and worked examples.

The website is the product. The CLI and MCP server are thin extras for AI assistants. There is no npm package.

## Product rules

- All photo operations remain local. No backend, API keys, analytics, upload or generated identity features. Your photo never leaves the device.
- Positioning: "Passport photos, sized exactly. Every measurement shown, your face never edited." We check sizes and positions; the issuing authority decides acceptance. Head height and eye line are measurements, never download blockers (browser and Node alike); results carry `checks` and `warnings`.
- Wording: do not use "compliant", "approved", "guaranteed" or "verified" as claims, and do not use "official" as a claim of status. Citing a source ("source: travel.state.gov") is fine. Write plainly; no marketing filler, no emoji.
- Independence statement, used on every site page and in PDF metadata: "PhotoMaster is an independent open-source project, not affiliated with or endorsed by any government or passport office." No government imagery, seals or styling.
- The face is never edited. Optional background replacement (on-device mask) exists for print presets. Where a preset's `backgroundEdit` is `forbidden` it is off by default with a warning, and outputs carry the note "Background replaced with PhotoMaster". Digital original modes copy bytes unchanged (no crop, no edits, no print sheet) and never edit.
- Saved projects include head positions when they are known (set by hand or found by face detection); the background mask is saved only while background replacement is on.

## Presets

- `PRESETS` and `PAPERS` in `apps/web/src/core/presets.ts` are the open size data: five print presets (`35x45`, `50x70`, `33x48`, `51x51`, `2x2`), one standard head rule each (the 2 × 2 in preset also has an eye-line rule), and four papers. `getPreset(id)` returns a copy and throws `INVALID_PRESET` for any other id. Do not add country-specific rules or claim any authority accepts a size; every range is the common published standard for that size.
- Shared strings live in `apps/web/src/core/text.ts` (`INDEPENDENCE_NOTE`, `BACKGROUND_NOTE`) and `apps/web/src/config.ts` (`DISCLAIMER`, `DOWNLOAD_NOTE`, `FACE_NOTICE`); import them, do not retype them.

## Checks and analysis

- `measurementChecks` (core, `apps/web/src/core/geometry.ts`) gives head, eyes, centre and resolution as `pass`, `fail` or `unknown`. `render`, `sheet` and `digital` return them in `checks`, with `warnings`.
- `analyzePhoto` (`apps/web/src/core/analysis.ts`; `analyzeFile` in `tools/node-tools/src/analysis.ts`) is measure-only: background evenness, shadow and colour, face lighting, exposure and sharpness, each `pass`, `warn` or `unknown` with a value and a tip. It never edits a photo, and it is not exposed by the CLI or MCP tools yet.
- Never turn a check into an approval. "Measurements fit" is the strongest wording.

## Interfaces

- CLI: `./scripts/photomaster` with `presets`, `inspect`, `crop`, `render`, `sheet`, `digital`, `project`, `layout`. MCP: `./scripts/photomaster-mcp` with 8 tools (`photomaster_presets`, `_inspect`, `_crop`, `_layout`, `_render`, `_sheet`, `_digital`, `_project`). `presets` lists the five size presets and the papers.
- Sheets: `--layout edge-to-edge|cut-marks` (MCP `sheetStyle`), `--orientation auto|portrait|landscape` (MCP `sheetOrientation`), `--photos N` (MCP `sheetPhotos`, default as many as fit, clamped), `--fill centred|corner` (MCP `sheetFill`, default centred), `--border-mm MM` (MCP `sheetBorderMm`, default none) and `--separator` (MCP `sheetSeparator`, default off), also stored on a project under the same field names. Defaults: edge-to-edge on 4x6, cut-marks on the other papers, orientation auto.
- `digital` writes one JPEG at exact pixels inside a KB range (never enlarges, quality search, `FILE_SIZE_UNREACHABLE`, `LOW_RESOLUTION`). Its size and KB flags are passed on the command line; they are not read from a preset.
- Exit codes: 2 invalid, 3 input (unsupported or unreadable photo), 4 output, 1 internal. Source paths are local inputs, not web URLs. HEIC/HEIF sources are refused by every preset (`UNSUPPORTED_IMAGE`; project files give `INVALID_SOURCE`).

## Site and offline

- Live at https://photomaster.example (GitHub: Mridhul14350/PhotoMaster). Site pages: `/`, `/studio/`, one page per size (`/35x45-photo/`, `/50x70-photo/`, `/33x48-photo/`, `/51x51-photo/`, `/2x2-photo/`), `/about/`, `/privacy/`, `/terms/`, `/accessibility/`. All of them are in English only. `apps/web/scripts/prerender.ts` prerenders all generated pages, plus the sitemap, `robots.txt`, social cards in `dist/og/` and the presets at `dist/data/presets.json`.
- SEO tooling: `apps/web/scripts/seo-audit.ts <built folder> [--live URL]` audits a build; `apps/web/scripts/indexnow.ts` (run by hand after a deploy, `--dry` first) tells Bing and other IndexNow engines which URLs changed. `apps/web/scripts/make-icons.ts` and `apps/web/scripts/make-og.ts` regenerate the icons and the default social card.
- A service worker (`apps/web/public/sw.js`) and manifest make the site installable and usable offline after the first visit (registered by `apps/web/src/pwa.ts`). It stores only the site's own files; photos never reach it.
- The host (Vercel) logs request data; the site sets no cookies and loads no third-party scripts. Fonts and models are self-hosted.

## Working here

- Use `pnpm dev`, `pnpm typecheck`, `pnpm test`, `pnpm test:e2e`, `pnpm build`. Heavy browser/build jobs go through `../research/heavy.sh` in this workspace; Chrome headless only, at most two workers. Never install another browser.
- Keep public documentation, source, tests and licenses consistent. `ACCEPTANCE.md`, `BRIEF.md`, `PLAN.md`, `notes/` and `docs/launch/`, `docs/design/` are internal and gitignored. No GitHub automation, publication or external services.
- Local checks must cover geometry, parsed physical output, actual CLI and MCP calls, browser handoff, privacy and keyboard accessibility. Tests do not replace human photo review.
- Deploy and publish only when the owner approves.
