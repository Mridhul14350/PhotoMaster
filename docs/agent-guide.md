# PhotoMaster for agents

PhotoMaster (https://photomaster.example, source https://github.com/Mridhul14350/PhotoMaster, MIT) runs entirely on the local machine. No API key, external model, upload or server is needed for the core, CLI or MCP. The website is the product; the CLI and MCP server are thin extras for AI assistants working on local files. The browser adds human review, auto-framing, camera capture and an optional local segmentation mask. We check sizes and positions; the issuing authority decides acceptance. Check the size and head ranges shown for each preset. There is no npm package.

PhotoMaster is an independent open-source project, not affiliated with or endorsed by any government or passport office.

What is here: five print size presets (`PRESETS`), measurement checks on every render, measure-only photo analysis, print sheets in two styles and orientations, and exact pixel and KB digital export.

From the repository root:

```sh
pnpm install
./scripts/photomaster presets --json
./scripts/photomaster inspect --input /absolute/photo.jpg --preset 2x2 --json
./scripts/photomaster crop --input /absolute/photo.jpg --preset 35x45 --json
./scripts/photomaster render --input /absolute/photo.jpg --preset 2x2 --format png --output /absolute/photo-sized.png --json
./scripts/photomaster sheet --input /absolute/photo.jpg --preset 35x45 --paper 4x6 --format pdf --output /absolute/print-sheet.pdf --json
./scripts/photomaster sheet --input /absolute/photo.jpg --preset 35x45 --paper letter --layout cut-marks --orientation landscape --format pdf --output /absolute/letter-sheet.pdf --json
./scripts/photomaster digital --input /absolute/photo.jpg --preset 51x51 --width 600 --height 600 --max-kb 240 --kb-bytes 1000 --output /absolute/upload.jpg --json
./scripts/photomaster project --input /absolute/photo.jpg --preset 35x45 --embed --output /absolute/photo.photomaster.json --json
./scripts/photomaster render --project /absolute/photo.photomaster.json --output /absolute/reviewed-crop.jpg --json
```

Open the saved project in the browser studio to review it. `--embed` makes a CLI project portable; without it, supply `--input` again when rendering. MCP project handoffs always embed the source. Source bytes can contain identifying EXIF metadata; project files intentionally preserve original bytes. Save and share them intentionally. Prepared PNG/JPEG exports normalize orientation and strip source EXIF except generated print metadata.

## Presets and coordinates

There are five presets, one per print size. Each has one standard head rule (and, for 2 × 2 in, an eye-line rule): the most common published range for that size, not any country's requirement. The tools check measurements against these ranges; they never decide acceptance.

| Id | Size | Head (crown to chin) | Eye line (up from the bottom) |
| --- | --- | --- | --- |
| `35x45` | 35 × 45 mm | 32–36 mm | not set |
| `50x70` | 50 × 70 mm | 31–36 mm | not set |
| `33x48` | 33 × 48 mm | 28–33 mm | not set |
| `51x51` | 51 × 51 mm | 35–40 mm | not set |
| `2x2` | 2 × 2 in (50.8 × 50.8 mm) | 25.4–34.925 mm (1–1⅜ in) | 28.575–34.925 mm (1⅛–1⅜ in) |

Use the id as `--preset` (CLI) or `presetId` (MCP and projects). `getPreset(id)` in `apps/web/src/core/presets.ts` returns a copy of one preset and throws `INVALID_PRESET` for any other id, including the six legacy ids (`us-passport`, `uk-passport`, `au-passport`, `general-id`, `us-online`, `uk-online`) and document ids. Every preset is print mode with `backgroundEdit` `unspecified`; the photo is cropped and sized, never retouched. `presets --json` (MCP `photomaster_presets`) lists the five presets and the four papers.

All crop and landmark coordinates are in **oriented original pixels**. `crop` is `{x,y,width,height}`. `landmarks` is `{centerX,crownY,eyesY,chinY}`. To propose a crop from manually reviewed landmarks:

```sh
./scripts/photomaster crop --input /absolute/photo.jpg --preset 35x45 --landmarks '{"centerX":600,"crownY":250,"eyesY":550,"chinY":1050}' --json
./scripts/photomaster render --input /absolute/photo.jpg --preset 2x2 --crop '{"x":0,"y":200,"width":1200,"height":1200}' --output /absolute/crop.jpg --json
./scripts/photomaster layout --preset 35x45 --paper a4 --json
```

Default output is 300 DPI; `--dpi` accepts 72–600. For print presets the output format is inferred from the output extension (`.jpg`/`.jpeg`, `.png`, `.pdf`). An explicit `--format` that contradicts a recognised extension fails with `FORMAT_EXTENSION_MISMATCH`, as do `.webp`, `.gif`, `.tif`/`.tiff`, `.bmp`, `.avif`, `.heic`, `.heif` and `.svg` outputs. An unknown or missing extension falls back to the project's format. Papers are `4x6`, `5x7`, `a4` and `letter`; sheet layout and orientation are set as described below. With `cut-marks`, margins and gaps are 3 mm. Photos per sheet are in the table below. Print PDFs at actual size / 100%, with fit-to-page disabled. JPEG/PNG pixel dimensions are rounded to nearest pixel; PDF photo and paper sizes use physical millimetres exactly. Canvas and Sharp use different resampling filters; fractional source boundaries can differ by less than one source pixel. The stored source/crop dimensions remain identical.

## Sheets: layout, orientation and exact digital files

**Sheet layout.** `layout`, `sheet` and the MCP `photomaster_layout` and `photomaster_sheet` tools take two optional settings:

- `--layout edge-to-edge|cut-marks` (MCP `sheetStyle`). `edge-to-edge` has no margins and no gaps: photos tile the paper from the corner (centred if there is leftover) and thin light-grey guides run only along shared edges, never inside a photo. Print it at a photo lab with "no borders / don't crop". `cut-marks` keeps 3 mm margins and gaps and draws corner marks outside every photo (home printer). Default: `edge-to-edge` on `4x6`, `cut-marks` on `5x7`, `a4` and `letter`.
- `--orientation auto|portrait|landscape` (MCP `sheetOrientation`). `auto` lays out both paper directions and keeps the one with more photos (ties go to portrait). The layout and the PDF page are oriented accordingly: `width`, `height`, `widthMm` and `heightMm` describe the page as printed, and `orientation` and `style` report what was chosen.
- `--photos N` (MCP `sheetPhotos`) sets how many photos to place. Default: as many as fit. Larger values are clamped to that maximum, and `N` must be a whole number of 1 or more (`INVALID_SHEET_PHOTOS`). Photo size never changes; fewer photos use the fewest rows that hold them.
- `--fill centred|corner` (MCP `sheetFill`). `centred` (default) puts the photo block in the middle of the paper. `corner` starts the block at the top-left, so the blank paper is one area at the right and bottom that can be reused for a second print. `placements` report the chosen positions.
- `--border-mm MM` (MCP `sheetBorderMm`, 0 to 10). Default: no border. A white border goes around each photo outside its exact size, so the photo keeps its physical size but each cell grows by 2 × MM; fewer photos fit. The border is white, so it shows once the photos are cut apart. 2 mm is the usual width.
- `--separator` (MCP `sheetSeparator`). Draws dotted cut lines on every side of each photo that needs cutting, including the outer sides of the photo block. Lines on the paper's own edge are left out. Default: off. Edge-to-edge sheets draw their guides dotted instead of solid.

Photos per sheet with the defaults (orientation auto):

| Preset (photo) | 4x6 (edge-to-edge) | A4 (cut-marks) | Letter (cut-marks) |
| --- | --- | --- | --- |
| `2x2` (50.8 × 50.8) | 6 (2 × 3) | 15 | 15 |
| `35x45` (35 × 45) | 8 (landscape 4 × 2) | 30 | 28 (landscape) |

With `edge-to-edge` on A4 and Letter: 20 for `2x2`, 36 for `35x45`. The other sizes (`50x70`, `33x48`, `51x51`) are not in this table: run `layout --preset <id> --paper <paper> --json` for their counts. A project can store `sheetStyle`, `sheetOrientation`, `sheetPhotos`, `sheetFill`, `sheetBorderMm` and `sheetSeparator`; an explicit argument overrides the project, and omitted arguments keep the project's values.

**Exact digital export.** `digital` writes one JPEG at exact pixels inside a file-size range, for forms that state both (for example 600 × 600 px at most 240 KB, or 200 × 230 px at 20 to 50 KB):

```sh
./scripts/photomaster digital --input /absolute/photo.jpg --preset 51x51 --width 600 --height 600 --max-kb 240 --kb-bytes 1000 --output /absolute/upload.jpg --json
./scripts/photomaster digital --input /absolute/photo.jpg --width 200 --height 230 --min-kb 20 --max-kb 50 --output /absolute/exam.jpg --json
```

`--width` and `--height` are required; `--preset` (or `presetId`), `--min-kb`, `--max-kb`, `--kb-bytes` (`1000` or `1024`, default `1024`; use `1000` when the form means decimal KB), `--crop`, `--project` and `--overwrite` are optional. The crop must have the same shape as the target. With `--input` and no `--crop`, a centred crop of the target shape is used; with a project, a different shape fails with `ASPECT_MISMATCH` and a suggested crop. The photo is only ever scaled down: a crop with fewer pixels than the target fails with `LOW_RESOLUTION`. JPEG quality is searched between 0.3 and 0.95 in at most 8 encodes to land inside the range, keeping the highest quality that fits. If even the highest quality is under `--min-kb`, the file is padded with a JPEG comment segment up to the minimum (`padded: true`, `paddedBytes`); the pixels and quality are unchanged, which satisfies forms with a minimum size. If even the lowest quality is over `--max-kb`, the command fails with `FILE_SIZE_UNREACHABLE`; choose fewer pixels.

The result carries `width`, `height`, `bytes`, `kb`, `kbBytes`, `minBytes`, `maxBytes`, `quality`, `padded`, `paddedBytes`, `encodes`, `backgroundReplaced`, `checks` (head, eyes and centre measurements, only when the pixel shape matches the preset shape), `fileChecks` (`pixels` and `filesize`) and `warnings`. The output must be a `.jpg` or `.jpeg` path.

## The size dataset

`PRESETS` and `PAPERS` (`apps/web/src/core/presets.ts`, exported from `apps/web/src/core/index.ts`) are the open spec data. `getPreset(id)` and `getPaper(id)` return copies. The built site serves the five presets as JSON at https://photomaster.example/data/presets.json. Each preset uses the `Preset` type in `apps/web/src/core/types.ts`: `id`, `name`, `widthMm`, `heightMm`, `headMinMm`/`headMaxMm`, `eyeMinMm`/`eyeMaxMm` (eye line measured up from the bottom edge), `backgroundEdit`, `mode` and `editingPolicy`.

- The ranges are the common published standard for each size, one rule per size. Do not describe them as any country's requirement.
- `backgroundEdit` is `unspecified` for all five today. `forbidden` would make background replacement off by default and warn when it is turned on.
- `presets --json` prints the same data as `{presets, papers}`.


## Checks and photo analysis

**Measurement checks** come back on `render`, `sheet` and `digital` as `checks`: `head`, `eyes`, `centre` and `resolution`, each `pass`, `fail` or `unknown`, with `valueMm`, `minMm`, `maxMm` or `ppi` and a plain message. They are measurements. A `fail` adds a line to `warnings`; the file is still written.

**Photo analysis** is measure-only and never edits a photo. `analyzePhoto(input, expected?)` in `apps/web/src/core/analysis.ts` takes RGBA pixels (plus an optional segmentation mask, face box and crop) and returns `PhotoCheck[]`: `background-even`, `background-shadow`, `background-colour`, `lighting-even`, `exposure`, `sharpness`. Each has `status` `pass`, `warn` or `unknown`, a `value` in percent or the unit the check describes, a `message` and a `tip`. In Node, `analyzeFile(path, {face?, crop?, expected?})` from `tools/node-tools/src/analysis.ts` reads a file; without a mask it reads the background from a border band, so pass `face` for the best result. The browser runs the same analysis with the on-device segmentation mask. It is not a CLI or MCP command yet. Present results as measurements with tips; expression, glasses and recency are for the person to check.

## JSON and file safety

For machine consumers use `./scripts/photomaster`; `pnpm cli` is a human convenience and package-manager messages may appear on stdout. The direct CLI prints a JSON envelope: `{ "ok": true, "result": ... }` or `{ "ok": false, "error": { "code": "...", "message": "..." } }`; `--json` makes it compact. Errors never contain file paths.

Exit codes:

| Code | Meaning | Error codes |
| --- | --- | --- |
| `0` | success | |
| `1` | internal failure | `INTERNAL_ERROR` |
| `2` | invalid command or data (the default for anything not listed below) | `FORMAT_EXTENSION_MISMATCH`, `PRESET_PROJECT_CONFLICT`, `INVALID_ARGUMENT`, `INVALID_JSON`, `INVALID_OUTPUT_KIND`, `PATH_NOT_ABSOLUTE` (MCP only), unknown preset or paper (`INVALID_PRESET`), invalid crop, `LOW_RESOLUTION`, `ASPECT_MISMATCH`, `INVALID_SHEET_STYLE`, `INVALID_SHEET_ORIENTATION`, `INVALID_SHEET_PHOTOS`, `INVALID_SHEET_FILL`, `INVALID_SHEET_BORDER`, `INVALID_SHEET_SEPARATOR`, `INVALID_DIGITAL_TARGET`, `FILE_SIZE_UNREACHABLE`, invalid project, and so on |
| `3` | source or input problem | `INPUT_NOT_FOUND`, `SOURCE_REQUIRED`, `INVALID_IMAGE`, `UNSUPPORTED_IMAGE`, `INVALID_INPUT`, `FILE_TOO_LARGE`, `PROJECT_NOT_FOUND` |
| `4` | output problem | `OUTPUT_EXISTS`, `OUTPUT_WRITE`, `OUTPUT_DIRECTORY`, `SOURCE_OVERWRITE` (also raised when the output is the `--project` file) |

Successful `render` and `sheet` results carry `checks`, a `warnings` array (empty when there is nothing to say) and, for prepared images and PDFs, `backgroundReplaced`. `checks` is the same measurement list the browser shows: `{id, status, valueMm?, minMm?, maxMm?, ppi?, message}` for `head`, `eyes`, `centre` and `resolution`, where `status` is `pass`, `fail` or `unknown` (no landmarks, or the preset gives no range). Each failing head, eye or centre check also adds its message to `warnings`, and so does background replacement for a preset whose `backgroundEdit` is `forbidden` (none of the five today); relay warnings to the person. No claim of acceptance appears in output.

HEIC and HEIF files are refused for every preset (`UNSUPPORTED_IMAGE`, exit 3, suggesting JPEG), including `project` and `crop`, so a print project is never written from a HEIC file. A project file that names a HEIC or HEIF source is invalid (`INVALID_SOURCE`).

`render --project` with `--preset` is an error (`PRESET_PROJECT_CONFLICT`) when the preset differs from the project's own. Simplest is to omit `--preset` when using `--project`. `--paper`, `--dpi` and `--crop` given on the command line override the project's values; omitted ones keep the project's.

Head height and eye line are measurements, not blockers, exactly as in the browser: when the project carries `landmarks` and either falls outside the preset's range, the render still succeeds, the matching `checks` entry is `fail` and `warnings` says so. Only hard geometry stops a render: a crop outside the photo (`INVALID_CROP`), wrong proportions (`ASPECT_MISMATCH`) or too few pixels (`LOW_RESOLUTION`). A project made by `--input` has no landmarks, so those checks are `unknown` until a project saved from the browser (or with landmarks added) is used. `--landmarks` and `--crop` must be JSON objects with numeric fields; `null`, arrays and other JSON fail with `INVALID_JSON` (exit 2).

Outputs use exclusive creation by default. `--overwrite` must be explicit; source files, source symlink aliases and the `--project` file itself remain protected, even with `--overwrite` (`SOURCE_OVERWRITE`). Parent output directories must exist. No destination path is inferred from a project. Paths may be absolute or relative to the working directory; this is a local file tool, not a sandbox. Give it access only to files you intend it to read and write. Source limits: 20 MiB and 40 megapixels; source formats: single-frame JPEG, PNG and WebP (HEIC and HEIF are refused). Portable JSON limit: 60 MiB. Unknown project versions, invalid geometry and insufficient crop resolution fail before rendering. Reading a project drops unknown keys and rebuilds it from known fields.

## Version 1 project schema

```json
{
  "version": 1,
  "presetId": "2x2",
  "source": {"name": "photo.jpg", "mime": "image/jpeg", "width": 1200, "height": 1600, "dataUrl": "data:image/jpeg;base64,..."},
  "crop": {"x": 0, "y": 200, "width": 1200, "height": 1200},
  "landmarks": {"centerX": 600, "crownY": 350, "eyesY": 650, "chinY": 1100},
  "dpi": 300,
  "paperId": "4x6",
  "sheetStyle": "edge-to-edge",
  "sheetOrientation": "auto",
  "format": "jpeg",
  "background": {"enabled": false, "color": "#ffffff", "tolerance": 32}
}
```

`presetId` is one of the five preset ids. `dataUrl`, `landmarks`, `sheetStyle` (`edge-to-edge` or `cut-marks`), `sheetOrientation` (`auto`, `portrait` or `landscape`), `sheetPhotos` (a whole number of 1 or more), `sheetFill` (`centred` or `corner`), `sheetBorderMm` (0 to 10) and `sheetSeparator` (boolean) are optional. `outputKind` is optional (`single` or `sheet`) and restores the browser preview/export intent; explicit CLI `render` and `sheet` commands choose their named output kind. Source width/height must match the decoded oriented image. `format` is `jpeg`, `png` or `pdf`. Background replacement is off by default. A mask is stored only while background replacement is on; when it is off the mask is dropped on validation. `landmarks` (head positions) are saved when known: set by hand or found by face detection. When enabled, the background requires `maskDataUrl`, a PNG data URL at exactly the source’s oriented dimensions with alpha 0 for background and 255 for foreground (fractional alpha supported). The interactive browser creates this mask; Node consumes it deterministically. `tolerance` is reserved editor metadata (0–100), not a second segmentation algorithm. Maximum mask data URL length is 20 million characters. Without a saved mask, Node background rendering fails with `MASK_REQUIRED`.

## MCP stdio

After `pnpm install`, use the executable wrapper below for a clean stdio transport. Package-manager lifecycle messages can pollute stdout, so do not put `pnpm mcp` directly in an MCP client configuration.

```json
{
  "mcpServers": {
    "photomaster": {
      "command": "/absolute/path/to/photomaster/scripts/photomaster-mcp",
      "args": []
    }
  }
}
```

Tools expose JSON-schema input/output and structured `{ok,result,error}` envelopes:

All path arguments (`input`, `projectPath`, `output`) must be absolute; relative paths fail with `PATH_NOT_ABSOLUTE`. Other rules match the CLI: format inferred from the output extension (`FORMAT_EXTENSION_MISMATCH`), a `presetId` that differs from `projectPath`'s preset is `PRESET_PROJECT_CONFLICT`, and the source and project files are never overwritten. `overwrite` and `paperId` have no schema default: omit them and the project's value (or `false`, or `4x6` for new projects) applies. Results carry `checks`, `warnings` and `backgroundReplaced` as described above. Error results set `isError` and use the same codes as the CLI exit table.

| Tool | Purpose | Key arguments |
| --- | --- | --- |
| `photomaster_presets` | List the five size presets and papers (preset ids work as `presetId`) | none |
| `photomaster_inspect` | Decode source metadata, optional preset check | `input`, optional `presetId` |
| `photomaster_crop` | Propose centered/manual-landmark crop | `input`, `presetId`, optional `landmarks` |
| `photomaster_layout` | Pure sheet geometry, placements and cut marks or edge guides | `presetId`, `paperId`, optional `dpi`, `sheetStyle`, `sheetOrientation`, `sheetPhotos`, `sheetFill`, `sheetBorderMm`, `sheetSeparator` |
| `photomaster_render` | One image or PDF | `output`, `input` or `projectPath`, optional `presetId`, `format`, `crop`, `dpi`, `overwrite` |
| `photomaster_sheet` | Print sheet image/PDF | render arguments plus `paperId`, `sheetStyle`, `sheetOrientation`, `sheetPhotos`, `sheetFill`, `sheetBorderMm`, `sheetSeparator` |
| `photomaster_digital` | One JPEG at exact pixels within a KB range | `output`, `widthPx`, `heightPx`, `input` or `projectPath`, optional `presetId`, `minKB`, `maxKB`, `kbBytes` (1000 or 1024), `crop`, `overwrite` |
| `photomaster_project` | Save portable browser handoff | `input`, `presetId`, `output`, optional `overwrite` |

Example `tools/call` arguments:

```json
{"name":"photomaster_sheet","arguments":{"input":"/absolute/photo.jpg","presetId":"35x45","paperId":"4x6","format":"pdf","output":"/absolute/sheet.pdf","overwrite":false}}
```

No network is involved. MCP logs use no source bytes; a tool call can write only its explicit output destination. PDF metadata (subject, creator and keywords) carries the note "PhotoMaster, an independent open-source tool, not affiliated with any government." Prepared JPEG and PNG files get an XMP note, "Background replaced with PhotoMaster", only when the background was replaced; PDFs list it in their keywords in that case. Keep output previews and a person’s photo review in your workflow before the photo is submitted anywhere.
