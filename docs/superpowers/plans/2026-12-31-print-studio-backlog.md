# Print Studio Backlog Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement backlog tasks 1–13 in order, extending PhotoMaster Print Studio and its local Windows Print Agent with capability-aware print settings, photo workflows, previews, and queue controls.

**Architecture:** Keep printer capabilities and job validation in the Python Print Agent; keep user interaction and batch editing in the React Print Studio. Use the Windows Print Schema/PrintTicket and spooler as the source of driver capabilities and submitted-job state. Reuse PhotoMaster's established sheet layout choices and keep preview composition aligned with print composition.

**Tech Stack:** React, TypeScript, Vite, Python 3.10+, FastAPI, Pillow, pywin32, Windows GDI/Print Spooler.

**Test Environment:** Run commands from the worktree root. In each PowerShell process that runs Python tests, first set `$env:PYTHONPATH='services\print-agent\src'`.

**Spec:**
- `.tasks/spec/spec-design-print-controls.md`
- `.tasks/spec/spec-design-photo-batch-layout.md`
- `.tasks/spec/spec-design-preview-and-queue.md`

## Global Constraints

- All photo operations remain local. No remote backend, cloud upload, analytics, or third-party photo service.
- The face is never edited. Crop and reposition are non-destructive; original source bytes remain unchanged.
- Expose a printer feature only when the selected driver reports it and the Print Agent can apply it. Never silently substitute an unsupported value.
- Do not change global Windows printer defaults.
- Preserve PhotoMaster's sheet behavior: `photos N` defaults to as many as fit and clamps to capacity; Auto orientation chooses the direction with more placements and ties resolve to Portrait; centred fill is the default; edge-to-edge is the default on 4x6 and cut-marks on 5x7, A4, and Letter; cut-marks use 3 mm margins and gaps.
- Copies are a per-job integer from 1 through 99, default 1.
- Keep current explicit print limitations and user-facing errors. Do not claim that preview guarantees physical print quality or acceptance.
- Do not run physical print jobs as automated tests.

## Review Focus

- A driver omits or changes a capability after paper/media selection; the UI and API must not invent or silently retain a now-unsupported choice. Test in Tasks 1, 5, 6, and 7.
- EXIF-oriented images or edge-touching crop rectangles could yield incorrect or out-of-bounds crops. Test in Tasks 3 and 11.
- A selected photo count exceeds sheet capacity or batch inputs have different dimensions. Test in Tasks 2 and 4.
- A setting changes while preview rendering is pending; stale output must not enable printing. Test in Task 8 and as settings are added in Tasks 9–12.
- A Windows spooler job disappears or rejects an action; the queue must not report a false completion or cancellation. Test in Task 13.

---

### Task 1: Driver-Reported Standard and High Quality

**Files:**
- Modify: `services/print-agent/src/photomaster_print/models.py`, `services/print-agent/src/photomaster_print/printers/windows.py`, `services/print-agent/src/photomaster_print/printers/base.py`, `services/print-agent/src/photomaster_print/api/routes.py`, `services/print-agent/src/photomaster_print/storage.py`
- Modify: `apps/web/src/ui/print/types.ts`, `apps/web/src/ui/print/api.ts`, `apps/web/src/ui/print/PrintStudio.tsx`
- Test: `services/print-agent/tests/test_printers.py`, `services/print-agent/tests/test_api.py`, `apps/web/tests/core/print-agent.test.ts`, `apps/web/tests/core/print-api.test.ts`, `apps/web/tests/e2e/print-studio.spec.ts`

**Interfaces:**
- Consumes: Existing `PrintOption`, `PrinterCapabilities.quality_levels`, and `PrintSettings.quality_id`.
- Produces: Capability values with an optional unambiguous semantic label; otherwise the original driver label/value remains available unchanged.

- [ ] **Step 1: Write `test_standard_high_are_only_labeled_when_reported`** in `test_printers.py` and a UI assertion proving unknown labels remain raw.
- [ ] **Step 2: Run `python -m unittest discover -s services\print-agent\tests -p test_printers.py -v` and `corepack pnpm exec tsx --test --test-concurrency=1 apps/web/tests/core/print-agent.test.ts`.** Confirm the new assertions fail for the expected missing mapping.
- [ ] **Step 3: Implement the mapping and display** without inferring quality from arbitrary DPI values or changing the selected driver value.
- [ ] **Step 4: Run `python -m unittest discover -s services\print-agent\tests -p test_printers.py -v`, `corepack pnpm exec tsx --test --test-concurrency=1 apps/web/tests/core/print-agent.test.ts apps/web/tests/core/print-api.test.ts`, and `corepack pnpm exec playwright test apps/web/tests/e2e/print-studio.spec.ts --workers=2`.** Verify capability changes invalidate incompatible saved selections.
- [ ] **Step 5: Commit Task 1** with a task-specific message and no unrelated files.

### Task 2: Ordered Multi-Photo Batch

**Files:**
- Modify: `services/print-agent/src/photomaster_print/models.py`, `services/print-agent/src/photomaster_print/images.py`, `services/print-agent/src/photomaster_print/jobs.py`, `services/print-agent/src/photomaster_print/api/routes.py`
- Modify: `apps/web/src/ui/print/types.ts`, `apps/web/src/ui/print/api.ts`, `apps/web/src/ui/print/PrintStudio.tsx`, `apps/web/src/ui/print/print.css`
- Test: `services/print-agent/tests/test_images.py`, `services/print-agent/tests/test_jobs.py`, `services/print-agent/tests/test_api.py`, `apps/web/tests/core/print-api.test.ts`, `apps/web/tests/e2e/print-studio.spec.ts`

**Interfaces:**
- Consumes: Existing image upload/metadata APIs and one-active-job `JobService`.
- Produces: An ordered client batch of local image IDs with per-item state; submission is sequential, never concurrent.

- [ ] **Step 1: Write `test_batch_submission_is_ordered_and_serial`** in `test_jobs.py` and a browser test for selection order, per-file errors, and the user's continue/stop choice after a failure.
- [ ] **Step 2: Run `python -m unittest discover -s services\print-agent\tests -p test_jobs.py -v` and `corepack pnpm exec playwright test apps/web/tests/e2e/print-studio.spec.ts --workers=2`.** Confirm the new assertions fail before implementation.
- [ ] **Step 3: Implement the ordered batch flow** using existing local image limits and job APIs; support removing/reordering items, retrying an individual failed item, and choosing whether later items continue after an item fails.
- [ ] **Step 4: Run `python -m unittest discover -s services\print-agent\tests -p test_jobs.py -v`, `python -m unittest discover -s services\print-agent\tests -p test_images.py -v`, and `corepack pnpm exec playwright test apps/web/tests/e2e/print-studio.spec.ts --workers=2`.** Verify no second physical job is submitted while one is active.
- [ ] **Step 5: Commit Task 2** with only its implementation and tests.

### Task 3: Per-Photo Crop and Reposition

**Files:**
- Modify: `services/print-agent/src/photomaster_print/models.py`, `services/print-agent/src/photomaster_print/api/routes.py`, `services/print-agent/src/photomaster_print/jobs.py`, `services/print-agent/src/photomaster_print/imaging/preview.py`
- Modify: `apps/web/src/ui/print/types.ts`, `apps/web/src/ui/print/api.ts`, `apps/web/src/ui/print/PrintStudio.tsx`, `apps/web/src/ui/print/print.css`
- Test: `services/print-agent/tests/test_preview.py`, `services/print-agent/tests/test_jobs.py`, `services/print-agent/tests/test_api.py`, `apps/web/tests/core/print-api.test.ts`, `apps/web/tests/e2e/print-studio.spec.ts`

**Interfaces:**
- Consumes: Task 2's ordered photo entry and local image identifier.
- Produces: Per-photo crop rectangle in oriented source pixels, validated and used identically by preview and print.

- [ ] **Step 1: Write `test_crop_is_applied_in_oriented_source_coordinates`** in `test_preview.py` and a browser test for independent per-photo crop state.
- [ ] **Step 2: Run `python -m unittest discover -s services\print-agent\tests -p test_preview.py -v` and `corepack pnpm exec playwright test apps/web/tests/e2e/print-studio.spec.ts --workers=2`.** Confirm they fail on missing crop handling or bounds validation.
- [ ] **Step 3: Implement non-destructive crop/reposition** with keyboard-operable controls; preserve original uploaded bytes.
- [ ] **Step 4: Run `python -m unittest discover -s services\print-agent\tests -p test_preview.py -v`, `python -m unittest discover -s services\print-agent\tests -p test_api.py -v`, and `corepack pnpm exec playwright test apps/web/tests/e2e/print-studio.spec.ts --workers=2`.** Verify the preview and submitted crop use the same rectangle.
- [ ] **Step 5: Commit Task 3** with only its implementation and tests.

### Task 4: Multiple Photos on One Page

**Files:**
- Modify: `services/print-agent/src/photomaster_print/models.py`, `services/print-agent/src/photomaster_print/api/routes.py`, `services/print-agent/src/photomaster_print/imaging/preview.py`, `services/print-agent/src/photomaster_print/jobs.py`
- Modify: `apps/web/src/ui/print/types.ts`, `apps/web/src/ui/print/api.ts`, `apps/web/src/ui/print/PrintStudio.tsx`, `apps/web/src/ui/print/print.css`
- Test: `services/print-agent/tests/test_preview.py`, `services/print-agent/tests/test_jobs.py`, `services/print-agent/tests/test_api.py`, `apps/web/tests/e2e/print-studio.spec.ts`

**Interfaces:**
- Consumes: Tasks 2–3's ordered photos and per-photo crop values.
- Produces: A deterministic N-up page layout using PhotoMaster's existing `photos`, orientation, fill, sheet-style, and cut-mark rules.

- [ ] **Step 1: Write `test_n_up_uses_existing_sheet_defaults_and_order`** in `test_preview.py` for photo count, order, capacity clamping, Auto orientation, and paper-specific defaults.
- [ ] **Step 2: Run `python -m unittest discover -s services\print-agent\tests -p test_preview.py -v`.** Confirm the current single-photo composer fails the N-up assertion.
- [ ] **Step 3: Implement N-up composition** reusing the existing PhotoMaster sheet defaults; keep one-photo-per-page as the default.
- [ ] **Step 4: Run `python -m unittest discover -s services\print-agent\tests -p test_preview.py -v` and `corepack pnpm exec playwright test apps/web/tests/e2e/print-studio.spec.ts --workers=2`.** Compare reported placements to the rendered page.
- [ ] **Step 5: Commit Task 4** with only its implementation and tests.

### Task 5: Borderless Printing and Expansion

**Files:**
- Modify: `services/print-agent/src/photomaster_print/models.py`, `services/print-agent/src/photomaster_print/jobs.py`, `services/print-agent/src/photomaster_print/printers/windows.py`, `services/print-agent/src/photomaster_print/printers/base.py`, `services/print-agent/src/photomaster_print/printers/gdi.py`, `services/print-agent/src/photomaster_print/api/routes.py`, `services/print-agent/src/photomaster_print/storage.py`
- Modify: `services/print-agent/src/photomaster_print/imaging/preview.py`, `apps/web/src/ui/print/types.ts`, `apps/web/src/ui/print/PrintStudio.tsx`, `apps/web/src/ui/print/print.css`, `services/print-agent/README.md`
- Test: `services/print-agent/tests/test_printers.py`, `services/print-agent/tests/test_gdi.py`, `services/print-agent/tests/test_preview.py`, `services/print-agent/tests/test_api.py`, `apps/web/tests/e2e/print-studio.spec.ts`

**Interfaces:**
- Consumes: Task 1's capability contract and the selected paper/media.
- Produces: Driver-reported borderless/expansion choices that the active print path can apply and preview; unsupported combinations remain unavailable.

- [ ] **Step 1: Write `test_borderless_is_applied_only_when_ticket_supports_it`** in `test_gdi.py` and a capability test for media-specific expansion values.
- [ ] **Step 2: Run `python -m unittest discover -s services\print-agent\tests -p test_gdi.py -v` and `python -m unittest discover -s services\print-agent\tests -p test_printers.py -v`.** Confirm they fail on the current forced-disabled/unsupported path.
- [ ] **Step 3: Implement PrintTicket-backed capability and job-setting application**; keep the feature disabled when the driver or GDI path cannot apply an option.
- [ ] **Step 4: Run `python -m unittest discover -s services\print-agent\tests -p test_gdi.py -v`, `python -m unittest discover -s services\print-agent\tests -p test_printers.py -v`, and `python -m unittest discover -s services\print-agent\tests -p test_preview.py -v`.** Document any physical-driver behavior that automation cannot establish.
- [ ] **Step 5: Commit Task 5** with implementation, tests, and directly related documentation.

### Task 6: High-Speed/Bidirectional Toggle

**Files:**
- Modify: `services/print-agent/src/photomaster_print/models.py`, `services/print-agent/src/photomaster_print/printers/windows.py`, `services/print-agent/src/photomaster_print/printers/base.py`, `services/print-agent/src/photomaster_print/printers/gdi.py`, `services/print-agent/src/photomaster_print/api/routes.py`, `services/print-agent/src/photomaster_print/storage.py`, `services/print-agent/src/photomaster_print/jobs.py`
- Modify: `apps/web/src/ui/print/types.ts`, `apps/web/src/ui/print/PrintStudio.tsx`
- Test: `services/print-agent/tests/test_printers.py`, `services/print-agent/tests/test_gdi.py`, `services/print-agent/tests/test_api.py`, `services/print-agent/tests/test_jobs.py`, `apps/web/tests/e2e/print-studio.spec.ts`

**Interfaces:**
- Consumes: Task 1's capability contract and Task 5's PrintTicket handling where applicable.
- Produces: A driver-reported high-speed setting that preserves the driver default and is part of preview/job settings.

- [ ] **Step 1: Write `test_high_speed_preserves_driver_default_when_unsupported`** in `test_printers.py` and a browser test for the capability-gated toggle.
- [ ] **Step 2: Run `python -m unittest discover -s services\print-agent\tests -p test_printers.py -v` and `corepack pnpm exec playwright test apps/web/tests/e2e/print-studio.spec.ts --workers=2`.** Confirm the missing control/application behavior.
- [ ] **Step 3: Implement the capability-gated toggle**; do not infer support from printer model names or expose a generic vendor-specific value.
- [ ] **Step 4: Run `python -m unittest discover -s services\print-agent\tests -p test_printers.py -v`, `python -m unittest discover -s services\print-agent\tests -p test_gdi.py -v`, and `corepack pnpm exec playwright test apps/web/tests/e2e/print-studio.spec.ts --workers=2`.**
- [ ] **Step 5: Commit Task 6** with only its implementation and tests.

### Task 7: Color or Black-and-White

**Files:**
- Modify: `services/print-agent/src/photomaster_print/models.py`, `services/print-agent/src/photomaster_print/printers/windows.py`, `services/print-agent/src/photomaster_print/printers/base.py`, `services/print-agent/src/photomaster_print/printers/gdi.py`, `services/print-agent/src/photomaster_print/api/routes.py`, `services/print-agent/src/photomaster_print/storage.py`, `services/print-agent/src/photomaster_print/jobs.py`
- Modify: `apps/web/src/ui/print/types.ts`, `apps/web/src/ui/print/PrintStudio.tsx`, `apps/web/src/ui/print/api.ts`
- Test: `services/print-agent/tests/test_printers.py`, `services/print-agent/tests/test_gdi.py`, `services/print-agent/tests/test_api.py`, `services/print-agent/tests/test_jobs.py`, `apps/web/tests/core/print-api.test.ts`, `apps/web/tests/e2e/print-studio.spec.ts`

**Interfaces:**
- Consumes: Existing driver-managed color ownership and Task 1 capability validation.
- Produces: A driver-applied color mode, with no second PhotoMaster color/grayscale conversion.

- [x] **Step 1: Write `test_color_mode_is_driver_managed`** in `test_gdi.py` and browser assertions for color-capable and monochrome-only printers.
- [x] **Step 2: Run `python -m unittest discover -s services\print-agent\tests -p test_gdi.py -v` and `corepack pnpm exec playwright test apps/web/tests/e2e/print-studio.spec.ts --workers=2`.** Confirm missing color-mode support.
- [x] **Step 3: Implement capability-gated Color/Black and white selection** and pass the exact selected driver setting through preview metadata and job submission without an additional PhotoMaster color conversion.
- [x] **Step 4: Run `python -m unittest discover -s services\print-agent\tests -p test_printers.py -v`, `python -m unittest discover -s services\print-agent\tests -p test_gdi.py -v`, and `corepack pnpm exec playwright test apps/web/tests/e2e/print-studio.spec.ts --workers=2`.**
- [x] **Step 5: Commit Task 7** with only its implementation and tests.

### Task 8: Complete Print Preview

**Files:**
- Modify: `services/print-agent/src/photomaster_print/models.py`, `services/print-agent/src/photomaster_print/imaging/preview.py`, `services/print-agent/src/photomaster_print/api/routes.py`
- Modify: `apps/web/src/ui/print/types.ts`, `apps/web/src/ui/print/api.ts`, `apps/web/src/ui/print/PrintStudio.tsx`, `apps/web/src/ui/print/print.css`
- Test: `services/print-agent/tests/test_preview.py`, `services/print-agent/tests/test_api.py`, `apps/web/tests/core/print-api.test.ts`, `apps/web/tests/e2e/print-studio.spec.ts`

**Interfaces:**
- Consumes: The effective settings and layout values produced by Tasks 1–7.
- Produces: A revisioned preview of the same composed pages that the job submits, with explicit color/driver limitations.

- [x] **Step 1: Write `test_preview_revision_covers_effective_settings`** in `test_preview.py` and a browser assertion for N-up/page-count output.
- [x] **Step 2: Run `python -m unittest discover -s services\print-agent\tests -p test_preview.py -v` and `corepack pnpm exec playwright test apps/web/tests/e2e/print-studio.spec.ts --workers=2`.** Confirm existing single-photo behavior misses the new preview inputs.
- [x] **Step 3: Extend the existing preview path**; do not create a second renderer or claim ICC soft-proofing that is not applied.
- [x] **Step 4: Run `python -m unittest discover -s services\print-agent\tests -p test_preview.py -v`, `python -m unittest discover -s services\print-agent\tests -p test_api.py -v`, and `corepack pnpm exec playwright test apps/web/tests/e2e/print-studio.spec.ts --workers=2`.** Verify stale previews never enable Print.
- [x] **Step 5: Commit Task 8** with only its implementation and tests.

### Task 9: Margin Controls

**Files:**
- Modify: `services/print-agent/src/photomaster_print/models.py`, `services/print-agent/src/photomaster_print/printers/gdi.py`, `services/print-agent/src/photomaster_print/imaging/preview.py`, `services/print-agent/src/photomaster_print/api/routes.py`, `services/print-agent/src/photomaster_print/storage.py`
- Modify: `services/print-agent/src/photomaster_print/jobs.py` for queue-time margin validation and the preview's hard-margin query
- Modify: `apps/web/src/ui/print/types.ts`, `apps/web/src/ui/print/PrintStudio.tsx`, `apps/web/src/ui/print/print.css`
- Test: `services/print-agent/tests/test_preview.py`, `services/print-agent/tests/test_gdi.py`, `services/print-agent/tests/test_api.py`, `apps/web/tests/e2e/print-studio.spec.ts`

**Interfaces:**
- Consumes: Task 8's shared preview/print page geometry.
- Produces: Four validated millimetre margins, linked by default, with 0 mm initial values and hard-margin warnings where printable bounds are known.

- [x] **Step 1: Add focused regression tests** for margin geometry, invalid settings, hard-margin warnings, API compatibility, and linked/unlinked UI behavior.
- [x] **Step 2: Confirm margins were not represented** in the existing model, page composer, or UI controls before implementation.
- [x] **Step 3: Implement margin application** in the shared page composer and expose the same values to preview and print.
- [x] **Step 4: Run focused Python tests, `corepack pnpm build`, and `corepack pnpm exec playwright test apps/web/tests/e2e/print-studio.spec.ts --workers=2`.** Verify unknown hard margins produce a warning instead of invented values.
- [x] **Step 5: Commit Task 9** with only its implementation and tests (`574b93e`).

### Task 10: Automatic and Manual Orientation

**Files:**
- Modify: `services/print-agent/src/photomaster_print/models.py`, `services/print-agent/src/photomaster_print/printers/gdi.py`, `services/print-agent/src/photomaster_print/imaging/preview.py`, `services/print-agent/src/photomaster_print/api/routes.py`, `services/print-agent/src/photomaster_print/storage.py`
- Modify: `apps/web/src/ui/print/types.ts`, `apps/web/src/ui/print/PrintStudio.tsx`
- Test: `services/print-agent/tests/test_preview.py`, `services/print-agent/tests/test_gdi.py`, `services/print-agent/tests/test_api.py`, `apps/web/tests/e2e/print-studio.spec.ts`

**Interfaces:**
- Consumes: Task 9's final page geometry and existing manual orientation control.
- Produces: `orientationMode` values Auto, Portrait, or Landscape; Auto resolves to a concrete orientation before preview and submission.

- [ ] **Step 1: Write `test_auto_orientation_matches_preview_and_driver`** in `test_preview.py` for best-fit behavior, manual overrides, square media, and ties.
- [ ] **Step 2: Run `python -m unittest discover -s services\print-agent\tests -p test_preview.py -v` and `corepack pnpm exec playwright test apps/web/tests/e2e/print-studio.spec.ts --workers=2`.** Confirm Auto is missing while manual orientation remains covered.
- [ ] **Step 3: Implement Auto resolution** without changing the selected physical paper size; preserve the existing manual control.
- [ ] **Step 4: Run `python -m unittest discover -s services\print-agent\tests -p test_preview.py -v`, `python -m unittest discover -s services\print-agent\tests -p test_gdi.py -v`, and `corepack pnpm exec playwright test apps/web/tests/e2e/print-studio.spec.ts --workers=2`.** Verify preview/driver orientation match.
- [ ] **Step 5: Commit Task 10** with only its implementation and tests.

### Task 11: Crop to Aspect Ratio

**Files:**
- Modify: `services/print-agent/src/photomaster_print/models.py`, `services/print-agent/src/photomaster_print/api/routes.py`, `services/print-agent/src/photomaster_print/imaging/preview.py`
- Modify: `apps/web/src/ui/print/types.ts`, `apps/web/src/ui/print/PrintStudio.tsx`, `apps/web/src/ui/print/print.css`
- Test: `services/print-agent/tests/test_preview.py`, `services/print-agent/tests/test_api.py`, `apps/web/tests/e2e/print-studio.spec.ts`

**Interfaces:**
- Consumes: Task 3's non-destructive crop rectangle and reposition controls.
- Produces: Ratio-lock choices Original, 1:1, 3:2, 4:3, 5:7, and Custom; selected ratio is validated and included in the effective preview revision.

- [ ] **Step 1: Write `test_aspect_ratio_crop_remains_inside_source`** in `test_preview.py` for standard ratios, custom positive ratios, containment, and low-resolution output.
- [ ] **Step 2: Run `python -m unittest discover -s services\print-agent\tests -p test_preview.py -v` and `corepack pnpm exec playwright test apps/web/tests/e2e/print-studio.spec.ts --workers=2`.** Confirm ratio-lock behavior is missing.
- [ ] **Step 3: Implement ratio locking** using oriented source pixels while preserving the original photo.
- [ ] **Step 4: Run `python -m unittest discover -s services\print-agent\tests -p test_preview.py -v`, `python -m unittest discover -s services\print-agent\tests -p test_api.py -v`, and `corepack pnpm exec playwright test apps/web/tests/e2e/print-studio.spec.ts --workers=2`.** Verify each photo's ratio remains independent in a batch.
- [ ] **Step 5: Commit Task 11** with only its implementation and tests.

### Task 12: Number of Copies

**Files:**
- Modify: `services/print-agent/src/photomaster_print/models.py`, `services/print-agent/src/photomaster_print/printers/windows.py`, `services/print-agent/src/photomaster_print/printers/gdi.py`, `services/print-agent/src/photomaster_print/jobs.py`, `services/print-agent/src/photomaster_print/api/routes.py`
- Modify: `apps/web/src/ui/print/types.ts`, `apps/web/src/ui/print/PrintStudio.tsx`
- Test: `services/print-agent/tests/test_gdi.py`, `services/print-agent/tests/test_jobs.py`, `services/print-agent/tests/test_api.py`, `apps/web/tests/e2e/print-studio.spec.ts`

**Interfaces:**
- Consumes: Tasks 8–11's complete page preview and effective job settings.
- Produces: Per-job `copies` from 1–99, default 1; driver-native handling when supported, otherwise repeated pages within one logical job.

- [ ] **Step 1: Write `test_copy_count_uses_driver_or_repeated_pages`** in `test_gdi.py` for count bounds, default 1, native copies, and repeated-page fallback.
- [ ] **Step 2: Run `python -m unittest discover -s services\print-agent\tests -p test_gdi.py -v` and `python -m unittest discover -s services\print-agent\tests -p test_api.py -v`.** Confirm copies are not currently accepted or applied.
- [ ] **Step 3: Implement copy validation and submission** without producing one independent spooler job per copy.
- [ ] **Step 4: Run `python -m unittest discover -s services\print-agent\tests -p test_gdi.py -v`, `python -m unittest discover -s services\print-agent\tests -p test_jobs.py -v`, and `corepack pnpm exec playwright test apps/web/tests/e2e/print-studio.spec.ts --workers=2`.** Verify preview reports the copy count and does not duplicate large images in memory.
- [ ] **Step 5: Commit Task 12** with only its implementation and tests.

### Task 13: PhotoMaster Print Queue Controls

**Files:**
- Modify: `services/print-agent/src/photomaster_print/models.py`, `services/print-agent/src/photomaster_print/jobs.py`, `services/print-agent/src/photomaster_print/api/routes.py`, `services/print-agent/src/photomaster_print/storage.py`, `services/print-agent/src/photomaster_print/printers/gdi.py`
- Modify: `apps/web/src/ui/print/types.ts`, `apps/web/src/ui/print/api.ts`, `apps/web/src/ui/print/PrintStudio.tsx`, `apps/web/src/ui/print/print.css`
- Test: `services/print-agent/tests/test_jobs.py`, `services/print-agent/tests/test_api.py`, `services/print-agent/tests/test_gdi.py`, `apps/web/tests/core/print-api.test.ts`, `apps/web/tests/e2e/print-studio.spec.ts`

**Interfaces:**
- Consumes: Tasks 2 and 12's ordered jobs and per-job copies.
- Produces: A local queue listing only agent-owned jobs, with stable PhotoMaster-to-spooler ID mapping and state-validated Pause, Resume, and Cancel.

- [ ] **Step 1: Write `test_pause_resume_cancel_use_owned_spooler_job`** in `test_jobs.py` for ownership, transitions, missing jobs, and rejected controls.
- [ ] **Step 2: Run `python -m unittest discover -s services\print-agent\tests -p test_jobs.py -v` and `python -m unittest discover -s services\print-agent\tests -p test_api.py -v`.** Confirm current single-job cancellation is insufficient.
- [ ] **Step 3: Implement queue persistence and controls** using Windows EnumJobs/GetJob/SetJob; map Cancel to spooler delete and run blocking calls off the request loop.
- [ ] **Step 4: Run `python -m unittest discover -s services\print-agent\tests -p test_jobs.py -v`, `python -m unittest discover -s services\print-agent\tests -p test_gdi.py -v`, and `corepack pnpm exec playwright test apps/web/tests/e2e/print-studio.spec.ts --workers=2`.** Verify unknown spooler state is never reported as confirmed success.
- [ ] **Step 5: Commit Task 13** with only its implementation and tests.

### Final Verification

- [ ] Run the focused Python, web-core, and Print Studio Playwright tests once on the integrated branch.
- [ ] Run `corepack pnpm build` and `corepack pnpm typecheck`.
- [ ] Run the Print Agent suite from `services/print-agent` with `PYTHONPATH=src`.
- [ ] Review the full branch for specification compliance, privacy, error handling, accessibility, and stale-preview/queue edge cases.
- [ ] Record unsupported hardware-only checks; do not run a physical print without a separate user request.
