---
title: Multi-Photo Selection, Cropping, and Page Layout
version: 1.0
date_created: 2026-12-31
tags: [design, print-agent, photo-layout]
---

# Introduction

This specification defines multi-photo preparation for Print Studio. It covers backlog tasks 2–4 and 11: selecting several photos, printing them sequentially, editing each crop, choosing an aspect ratio, and arranging multiple photos on one sheet.

## 1. Purpose & Scope

The audience is the Print Studio and local Print Agent implementer. The feature supports both a sequential one-photo-per-job workflow and an N-up sheet workflow in which several photos are placed on one physical page.

Photos remain local. The browser selects files and sends their bytes to the loopback Print Agent. Crop and reposition operations are non-destructive and must never retouch or alter a person's face. This specification does not add automated identity generation or remote storage.

## 2. Definitions

- **Batch**: An ordered set of selected photos submitted through one Print Studio workflow.
- **Crop**: A source-space rectangle selected from a photo for output; the original photo remains unchanged.
- **Aspect ratio**: The crop width divided by its crop height.
- **N-up sheet**: One physical paper page containing multiple photo cells.
- **Cell**: The fixed physical area reserved for one photo in an N-up layout.

## 3. Requirements, Constraints & Guidelines

- **REQ-001**: Allow multiple supported photos to be selected in one browser file-picker operation. Show them in selection order and allow removal and reordering before printing.
- **REQ-002**: Keep each selected photo's crop, aspect ratio, fit mode, upload state, preview, and print result independent from other photos in the batch.
- **REQ-003**: Provide crop and reposition controls per photo. The user can move the crop within the oriented source image, resize it, and lock it to an aspect ratio. Crop edits never overwrite the source bytes.
- **REQ-004**: Provide aspect-ratio choices for Original, 1:1, 3:2, 4:3, 5:7, and Custom. Custom uses a positive width-to-height ratio. Every crop must remain inside the oriented source image and contain enough pixels for the selected output size.
- **REQ-005**: In one-photo-per-job mode, submit batch items sequentially in the displayed order. Never submit two active physical jobs concurrently through this workflow. Show per-photo queued, printing, completed, or failed state. A failed item must not erase completed results; the user can retry that item or stop the remaining batch.
- **REQ-006**: Keep **One photo per page** as the default output mode. Sheet mode reuses PhotoMaster's existing `photos N` behavior: default to as many photos as fit, allow a positive whole-number override, and clamp the effective count to the physical page capacity. Fill cells in selection order.
- **REQ-007**: N-up cells use the selected output photo size and aspect ratio. Crop each photo independently to fill its cell; show the crop for every photo before submission. If the selected photo count exceeds the page capacity, create additional pages without changing order.
- **REQ-008**: Reuse PhotoMaster's deterministic sheet defaults: Auto orientation chooses the direction that fits more photos and ties resolve to Portrait; `centred` fill is the default; `edge-to-edge` is the default on 4x6 paper and `cut-marks` on 5x7, A4, and Letter. Cut-marks use the existing 3 mm margins and gaps. Borderless output remains separately gated by printer capability and the print-controls specification.
- **REQ-009**: The preview must show every photo, crop, cell boundary, page break, and cut mark in the same order and geometry that will be printed.
- **REQ-010**: Validate each source using the existing Print Agent image limits. Report a per-file error and allow the remaining valid batch items to be prepared.
- **CON-001**: No photo may be uploaded to a remote endpoint or placed in a service-worker cache.
- **CON-002**: Do not silently crop, rotate, resize upward, or change aspect ratio. Show the effective crop and any low-resolution warning before printing.
- **GUD-001**: Keep the output mode explicit: one photo per page/job is the default; N-up is a deliberate user choice.
- **GUD-002**: Provide keyboard-operable crop positioning and visible focus states in addition to pointer dragging.

## 4. Interfaces & Data Contracts

Represent a batch as an ordered collection of photo entries. Each entry needs a local image identifier, original metadata, crop rectangle in oriented source pixels, selected aspect ratio, fit mode, and per-item state. Batch-level settings include output mode, sheet count, shared cell ratio, paper, orientation, margins/gaps, and cut-mark choice.

The Print Agent must receive the crop and layout values used by preview and printing. The server validates numeric bounds, photo ownership/availability, crop containment, and computed page dimensions before accepting a job. Do not trust browser-supplied pixel or physical dimensions without validation.

## 5. Acceptance Criteria

- **AC-001**: Given several supported files selected together, when the picker closes, then each appears in selection order with an independent remove action.
- **AC-002**: Given two photos with different crops, when one crop is moved, then the other photo's crop and preview remain unchanged.
- **AC-003**: Given a locked 1:1 crop, when the user resizes or repositions it, then the ratio remains square and the rectangle stays inside the source.
- **AC-004**: Given an image too small for the requested physical output, when its crop is previewed, then a resolution warning appears without silently enlarging the source.
- **AC-005**: Given a three-photo batch in one-photo-per-job mode, when printing begins, then jobs are submitted one at a time in selection order and each item gets its own visible state.
- **AC-006**: Given one failed batch item, when it fails, then prior completed items remain recorded and later items follow the user's continue/stop choice.
- **AC-007**: Given N-up mode with five photos and an explicit four-photo count, when preview renders, then page one contains the first four photos and page two contains the fifth.
- **AC-008**: Given N-up mode, when a crop, layout count, orientation, or margin changes, then the preview updates to the exact resulting page geometry before printing is enabled.
- **AC-009**: Given one invalid source in a multi-file selection, when it is rejected, then its error is shown without discarding other valid selections.

## 6. Test Automation Strategy

- **Test Levels**: Unit tests for crop geometry and deterministic grid selection; API tests for input validation and page limits; UI tests for independent crop state and batch order; end-to-end tests for multi-file selection, per-photo preview, and sequential submission.
- **Test Data Management**: Use generated JPEG/PNG fixtures and deterministic crop rectangles. Clean up temporary local uploads after test completion.
- **CI/CD Integration**: Run focused browser and Python tests in the existing project test setup.
- **Coverage Requirements**: Every requirement above needs a focused regression case; no numeric coverage threshold is introduced.
- **Performance Testing**: Measure memory and preview latency for the largest supported batch and N-up page. Render previews at the existing bounded preview resolution.
- **Manual Checks**: Verify trimming marks, physical spacing, and color with a real printer; automated image geometry does not prove physical output.

## 7. Rationale & Context

Common printer software presents print layout as a deliberate choice and offers predictable photo-per-page layouts. PhotoMaster already defines a `photos N` control, an as-many-as-fit default, Auto orientation, centred fill, and paper-dependent sheet styles in `docs/agent-guide.md`. Reusing those choices avoids a second layout contract and keeps the Print Studio consistent with the existing CLI/MCP sheet behavior.

The current Print Agent stores one uploaded image and accepts one image ID per job. Its job service permits only one active job. A batch therefore needs explicit ordered state and serial submission; it must not pretend that multiple independent uploads are one completed job.

## 8. Dependencies & External Integrations

### External Systems
- **EXT-001**: Browser File API for local multi-file selection and the loopback Print Agent for local image storage and printing.

### Third-Party Services
- **SVC-001**: None.

### Infrastructure Dependencies
- **INF-001**: Existing authenticated Print Agent API, bounded image store, page renderer, and local print queue.

### Data Dependencies
- **DAT-001**: Source image metadata and driver-reported page dimensions/capabilities.

### Technology Platform Dependencies
- **PLT-001**: Existing browser React UI and Python/Pillow print renderer.

### Compliance Dependencies
- **COM-001**: Preserve local-only photo handling and the rule that faces are never edited.

## 9. Examples & Edge Cases

- Five photos with an explicit four-per-page count produce two preview pages; selection order is preserved across the page boundary.
- With no explicit photo count, the selected page and photo size determine the largest fitting count, clamped to physical capacity.
- A portrait source in a landscape cell can be cropped to the cell ratio or fit with blank space according to the user's selected fit mode; it is never stretched without an explicit stretch choice.
- A crop rectangle at an image edge cannot be dragged beyond the source boundary.
- If an upload expires before its queued item is printed, the item fails visibly and can be reselected; it is not silently replaced by another photo.
- A batch can include files with different source dimensions and color modes, but each retains independent metadata and crop state.

## 10. Validation Criteria

- The batch order, per-photo crop state, and rendered page order are deterministic.
- One-photo-per-page remains the default and submits sequentially.
- N-up output reuses the existing PhotoMaster photo-count, orientation, fill, and paper-specific sheet-style behavior.
- Invalid or insufficient source data is reported per item without losing valid entries.
- Browser preview and agent print composition use the same validated crop and layout inputs.

## 11. Related Specifications / Further Reading

- Backlog: `../tasks.md` tasks 2–4 and 11.
- Workspace references: `../../services/print-agent/src/photomaster_print/images.py`, `../../services/print-agent/src/photomaster_print/jobs.py`, `../../services/print-agent/src/photomaster_print/imaging/preview.py`, `../../apps/web/src/ui/print/PrintStudio.tsx`, and `../../docs/agent-guide.md` sections on sheets and orientation.
- [Epson: Select Basic Options](https://files.support.epson.com/htmldocs/r3000_/r3000_00ug/print_comp.4.4.html), checked 2026-12-31.
- [Epson: Making Settings on the Main Menu](https://files.support.epson.com/htmldocs/r800__/r800__rf/softw_2.htm), checked 2026-12-31.
