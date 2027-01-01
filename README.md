<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/hero-dark.webp">
  <img src="docs/screenshots/hero-light.webp" alt="PhotoMaster private photo studio: select a document, frame a synthetic demo photo and preview an accurately sized print sheet" width="1000">
</picture>

# PhotoMaster

**Passport photos, sized exactly. Every measurement shown, your face never edited.**

**[Open PhotoMaster →](https://photomaster.example)** · [Size guides](https://photomaster.example/35x45-photo/) · [Presets (JSON)](https://photomaster.example/data/presets.json)

A free, open-source (MIT) photo studio that runs in your browser. Pick a size, add a photo, and it frames the photo to the size's head range, shows the measurements, and exports a print sheet, a single photo or an upload file. No account, upload, paywall or watermark. Your photo never leaves your device.

Size guides: [35 × 45 mm](https://photomaster.example/35x45-photo/), [50 × 70 mm](https://photomaster.example/50x70-photo/), [33 × 48 mm](https://photomaster.example/33x48-photo/), [51 × 51 mm](https://photomaster.example/51x51-photo/) and [2 × 2 in](https://photomaster.example/2x2-photo/), in English.

PhotoMaster is an independent open-source project, not affiliated with or endorsed by any government or passport office. We check sizes and positions; the issuing authority decides acceptance.

## Features

- **Five print sizes, one standard rule each.** 35 × 45 mm, 50 × 70 mm, 33 × 48 mm, 51 × 51 mm and 2 × 2 in. Each shows its head range, and 2 × 2 in also shows its eye line. These are common published ranges, not any country's rule.
- **Auto-framing on your device.** After a one-line notice, face detection runs in your browser and frames the photo to the size's head and eye ranges. Drag, zoom and arrow keys always work.
- **Live measurements and photo checks.** Head height, eye line, centring and resolution against the size's range, plus measure-only checks for background evenness, shadow and colour, lighting, exposure and sharpness. Each shows its value and the allowed range. A "You check" list covers what software cannot judge: expression, glasses, how recent the photo is.
- **Print six on a 4×6 in sheet.** Photos sit edge to edge. Landscape packing fits 8 photos of 35×45 mm on the same paper. A4 and US Letter sheets have cut marks. Output is JPEG, PNG or a PDF at exact physical size.
- **Exact digital uploads.** A JPEG at the exact pixel size you enter, with the file size inside the range you enter, for example 600×600 px at 240 KB or less.
- **Camera capture with hints.** A live overlay shows the head outline and eye line, with on-device hints for face found, distance, tilt and lighting, and a timer. Nothing is recorded or uploaded.
- **Offline and installable.** After the first visit the site works offline and can be installed as an app. The face model is stored the first time face assist runs.
- **English.** The studio, home page, size pages and legal pages are in English.

## Privacy

Your photo never leaves your device. Face detection, framing, background checks and every export run in your browser. There is no account, no cookies, no analytics and no third-party scripts; fonts and models are self-hosted.

The site is hosted on Vercel, which, like any host, logs request data such as IP addresses. That is separate from your photo, which is never sent.

Photos stay in memory unless you save a project or download an output. A project file contains the photo, settings and head positions (set by you or found by face detection), and the background mask only while background replacement is on. The photo keeps its original metadata, so share project files deliberately.

Site pages: [privacy](https://photomaster.example/privacy/), [terms](https://photomaster.example/terms/) (provided as is, no warranty), [accessibility](https://photomaster.example/accessibility/), [about](https://photomaster.example/about/).

## What it doesn't do

- **Decide acceptance.** We check sizes and positions; the issuing authority decides acceptance. Rules change, so check the current requirements of the place you submit to before you apply.
- **Edit your face.** No retouching, smoothing or reshaping. The only edit on offer is an optional background replacement, off by default, with a warning at the toggle. Output with a replaced background carries a metadata note.
- **Judge everything.** Expression, glasses, head coverings, likeness and recency are yours to check against the rules that apply to you.
- **Print for you.** Export the sheet and order it at a photo counter.
- **Cover every rule.** Five standard sizes are a start. The studio does not list country-specific rules.

## Run locally

```sh
pnpm install && pnpm dev
```

Open http://127.0.0.1:4319. Needs Node.js 24+ and pnpm 11+. `pnpm build` type-checks, builds and prerenders a static site into `dist/` (the home page, studio, size pages, legal pages, sitemap, social cards and the presets JSON). Other scripts: `pnpm typecheck`, `pnpm test` (core and Node tests, including real CLI and MCP processes), `pnpm test:e2e` (builds, then Playwright with installed Chrome).

## Repository structure

- `apps/web/`: the website, frontend photo logic, assets, site scripts and web tests.
- `tools/node-tools/`: the Node CLI and MCP adapters, which currently import the photo core from `apps/web/src/core/`.
- `services/print-agent/`: the Windows-first Python package foundation; it has no API or printer integration yet.

## For AI assistants (CLI and MCP)

The website is the product. The command-line tool and MCP server are small extras that run the same TypeScript core on local files, with no network. There is no npm package: clone the repository and run `pnpm install`. Use the wrappers, not `pnpm`, so stdout stays clean.

```sh
./scripts/photomaster presets --json
./scripts/photomaster inspect --input /path/photo.jpg --preset 2x2 --json
./scripts/photomaster sheet --input /path/photo.jpg --preset 35x45 --paper 4x6 --output /path/sheet.pdf --json
./scripts/photomaster digital --input /path/photo.jpg --preset 51x51 --width 600 --height 600 --max-kb 240 --kb-bytes 1000 --output /path/upload.jpg --json
./scripts/photomaster-mcp
```

- **CLI commands:** `presets`, `inspect`, `crop`, `render`, `sheet`, `digital`, `project`, `layout`. Sheet flags: `--layout edge-to-edge|cut-marks`, `--orientation auto|portrait|landscape`, `--photos N`, `--fill centred|corner`, `--border-mm MM` and `--separator`. `digital` writes one JPEG at exact `--width` and `--height` inside `--min-kb` to `--max-kb`, never enlarging.
- **MCP tools** (stdio, absolute paths only): `photomaster_presets`, `photomaster_inspect`, `photomaster_crop`, `photomaster_layout`, `photomaster_render`, `photomaster_sheet`, `photomaster_digital`, `photomaster_project`. Results carry `checks` and `warnings`; head height and eye line are measurements, not blockers.
- **Presets:** five ids, `35x45`, `50x70`, `33x48`, `51x51` and `2x2`, work as `--preset` or `presetId`. `presets` lists them with their head ranges. An unknown id fails with `INVALID_PRESET`. The measure-only photo analysis is a library function (`analyzePhoto`, `analyzeFile`), not a CLI or MCP command.

Schemas, exit codes and MCP configuration: [docs/agent-guide.md](docs/agent-guide.md). Repository instructions: [AGENTS.md](AGENTS.md). The site serves [llms.txt](https://photomaster.example/llms.txt).

## The size presets

The open, MIT-licensed core of the project. The site, CLI and MCP all read the same TypeScript file, and the built site serves the presets as [JSON](https://photomaster.example/data/presets.json).

- Presets and papers: `apps/web/src/core/presets.ts` (`PRESETS`, `PAPERS`, `getPreset`, `getPaper`).
- Each preset: `id`, `name`, `widthMm`, `heightMm`, `headMinMm` and `headMaxMm`, `eyeMinMm` and `eyeMaxMm` (eye line measured up from the bottom edge, 2 × 2 in only), `backgroundEdit`, `mode` and `editingPolicy`.
- Each size has one standard head rule. These are common published ranges, not any country's requirement.

**Wrong range?** [Open an issue](https://github.com/Mridhul14350/PhotoMaster/issues) and say which size and what source you checked.

## Contributing

To change a size, edit `PRESETS` in `apps/web/src/core/presets.ts`, then run `pnpm typecheck && pnpm test`. `pnpm build` regenerates the size pages and the presets JSON.

Pull requests for the code and accessibility are welcome too. Keep photo handling on the device: no upload, analytics or third-party scripts.

## License

Code and data are [MIT](LICENSE). Dependency, model, font and demo-image provenance is in [CREDITS.md](CREDITS.md) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). The demo portraits are synthetic; never submit one with an application.
