---
title: Print Preview and Local Job Queue
version: 1.0
date_created: 2026-12-31
tags: [design, print-agent, preview, queue]
---

# Introduction

This specification defines preview and queue behavior for Print Studio. It covers backlog tasks 8 and 13: review the exact output before printing, then view, pause, resume, or cancel PhotoMaster print jobs.

## 1. Purpose & Scope

The audience is the Print Studio and local Print Agent implementer. The current product already provides a one-photo page preview and a single-job status panel. This specification preserves that behavior and extends it to all effective settings, multi-photo sheets, batches, and a persistent view of PhotoMaster-created jobs.

All operations remain local. The queue view manages only jobs created by this PhotoMaster agent; it must not expose or control unrelated applications' print jobs.

## 2. Definitions

- **Effective settings**: The validated settings actually passed to both page composition and the selected printer driver.
- **Spooler job ID**: The Windows Print Spooler identifier returned for a submitted document.
- **PhotoMaster job ID**: A stable local identifier used by the UI and agent; it maps to a printer name and, after submission, a spooler job ID.
- **Preview**: A visual approximation of page layout and image placement, not a guarantee of color, printer behavior, or acceptance.
- **Terminal state**: Completed, failed, or cancelled; no further job actions are available.

## 3. Requirements, Constraints & Guidelines

- **REQ-001**: Render a preview before enabling Print. The preview must use the exact current crop, page size, orientation, fit mode, media, margins, borderless expansion, N-up layout, and copies values that will be submitted.
- **REQ-002**: Mark the preview stale after any relevant setting or source change. Disable submission until a preview for the current settings revision is ready.
- **REQ-003**: Show the physical page ratio and printable area when available, configured margins, crop/trim, photo boundaries, N-up cut marks, page count, and copy count.
- **REQ-004**: State plainly that screen color is approximate and driver/device output can differ. The current renderer does not apply ICC soft proof; do not label it as color-proofed.
- **REQ-005**: Provide a queue view listing PhotoMaster jobs with printer, photo/batch summary, submission time, progress/status, and available actions. Do not list unrelated Windows spooler jobs.
- **REQ-006**: Support per-job Pause, Resume, and Cancel when the job state and printer allow the operation. For a submitted job, map Cancel to the Windows spooler delete operation; do not use the legacy cancel command. Disable unavailable actions and explain why.
- **REQ-007**: Use Windows spooler status as the authority for submitted physical jobs. Keep a stable PhotoMaster ID mapped to its printer and spooler ID. Reconcile the mapping after UI reload or agent restart when possible.
- **REQ-008**: A queued but not-yet-submitted PhotoMaster job can be paused, resumed, or cancelled by the local agent. A submitted job uses the Windows spooler control operation. Run blocking spooler calls away from the UI request loop.
- **REQ-009**: Treat spooler disappearance or rejected control as an explicit unknown/failure state. Never claim completion or cancellation without evidence from the agent/spooler.
- **REQ-010**: Show terminal jobs in recent local history and keep the active queue view focused on queued, paused, or printing jobs.
- **CON-001**: Do not accept arbitrary printer names or spooler job IDs from the browser as authority to control jobs. Resolve every action through a PhotoMaster job ID owned by the agent.
- **CON-002**: Cancellation may no longer be possible after the printer has buffered output. Explain that a successful cancel request means the spooler accepted the operation, not that already-marked paper can be recalled.
- **GUD-001**: Keep preview rendering and spooler status separate: a valid preview proves the selected layout, not physical printer acceptance.
- **GUD-002**: Poll active queue items at a bounded interval and provide a manual refresh. Report failures rather than silently retaining stale status.

## 4. Interfaces & Data Contracts

Extend the local API with a queue-list operation and per-PhotoMaster-job pause, resume, and cancel operations. The browser sends the PhotoMaster job ID only. The agent resolves the printer and spooler ID from its own job store, validates the requested state transition, performs the Windows operation, and returns the latest job representation.

The job representation must distinguish queued, printing, paused, completed, failed, cancelled, and unknown states. It must include whether each action is currently available and a user-safe failure message. Persist the mapping needed to reconcile active jobs without persisting photo bytes beyond the existing local retention policy.

## 5. Acceptance Criteria

- **AC-001**: Given an image and valid settings, when the preview is current, then Print is enabled and the preview shows the same page geometry that the agent will submit.
- **AC-002**: Given a setting changes while preview is visible, when the user attempts to print, then the preview is marked stale and submission is disabled until the matching revision renders.
- **AC-003**: Given an N-up batch or multiple copies, when the preview renders, then the user can see the page count, photo order, copies, margins, and cut marks.
- **AC-004**: Given a current preview, when color management is not applied, then the UI identifies the preview as approximate and does not claim that screen and paper colors will match.
- **AC-005**: Given PhotoMaster and unrelated jobs exist in the Windows queue, when the PhotoMaster queue loads, then only PhotoMaster-owned jobs are listed.
- **AC-006**: Given a paused PhotoMaster spooler job, when Resume is selected, then the agent requests resume for that exact mapped job and returns its updated status or a clear error.
- **AC-007**: Given a queued or printing PhotoMaster job, when Pause or Cancel is selected, then only that job is affected; unsupported transitions are rejected and shown.
- **AC-008**: Given the Windows spooler no longer reports a mapped job, when the UI refreshes, then the agent reports an explicit unknown/terminal reconciliation result and does not claim success without evidence.
- **AC-009**: Given a spooler call is slow, when an action is requested, then the UI remains responsive and reports pending/error status.
- **AC-010**: Given the UI reloads while jobs remain in the spooler, when the agent reconnects, then it reconciles PhotoMaster-owned jobs where persisted mapping is available.

## 6. Test Automation Strategy

- **Test Levels**: Unit tests for state transitions and ownership checks; API tests for queue listing and job actions; UI tests for stale preview, action availability, and error messages; end-to-end tests with a fake Print Agent and fake spooler adapter.
- **Test Data Management**: Use synthetic images and fake spooler job identifiers. Never send physical print jobs from automated test runs.
- **Windows Acceptance**: Manually verify pause, resume, and delete/cancel behavior on Windows with an installed printer. Verify a queued job and a job already printing, including driver cases where cancellation is unavailable.
- **CI/CD Integration**: Use the repository's existing Web and Python test runners. Full physical-printer behavior cannot be validated in CI.
- **Coverage Requirements**: Every state transition and authorization boundary above needs a focused test; no numeric coverage target is introduced.
- **Performance Testing**: Verify that preview generation and spooler polling do not block browser interactions or agent health checks.

## 7. Rationale & Context

Epson's driver documentation places print preview before physical output and exposes page layout and a printable-area indicator. PhotoMaster already renders a single-photo preview and prevents printing against a stale preview; the new contract extends that same guard to the additional settings and batch layouts.

Microsoft documents Windows `SetJob` operations for pausing, resuming, and deleting jobs, plus `EnumJobs`/`GetJob` for queue status. Spooler calls can block, and job control depends on the job still existing and being controllable. Therefore queue operations are asynchronous to the UI, scoped to PhotoMaster-owned IDs, and explicit about uncertain outcomes.

## 8. Dependencies & External Integrations

### External Systems
- **EXT-001**: Windows Print Spooler, for submitted job enumeration, status, pause, resume, and delete.

### Third-Party Services
- **SVC-001**: None. Preview, queue mapping, and job control remain local.

### Infrastructure Dependencies
- **INF-001**: Authenticated loopback Print Agent API, local job store, current page renderer, and local state database.

### Data Dependencies
- **DAT-001**: Effective print settings and local mapping between PhotoMaster jobs and Windows spooler jobs.

### Technology Platform Dependencies
- **PLT-001**: Windows Print Spooler APIs and the existing browser preview UI.

### Compliance Dependencies
- **COM-001**: Preserve local-only photo handling and make no guarantee that a preview means a print will be accepted or match the screen.

## 9. Examples & Edge Cases

- Changing paper orientation while a preview is rendering invalidates that preview; the old image cannot enable Print.
- A job is cancelled before submission; the local worker stops without creating a spooler job.
- A printing job has already delivered pages to the printer; a later cancel may stop remaining pages but cannot recall printed paper.
- The spooler deletes a job outside PhotoMaster; the queue must show that its state can no longer be confirmed instead of presenting it as completed.
- The agent restarts while the spooler still owns a PhotoMaster job; persisted mapping allows the queue to reattach. If mapping is missing, do not claim ownership based only on a matching document title.
- The preview includes multiple copies as a count and does not allocate a huge in-memory image by duplicating the page for every copy.

## 10. Validation Criteria

- Print is enabled only for the current preview revision.
- Preview layout reflects the complete effective job settings and displays its limitations.
- Queue entries and actions are scoped to PhotoMaster-created jobs.
- Pause, resume, and cancel outcomes are confirmed by the agent/spooler or reported as uncertain.
- Automated tests use fake spooler behavior; physical queue behavior is verified manually on Windows.

## 11. Related Specifications / Further Reading

- Backlog: `../tasks.md` tasks 8 and 13.
- Workspace references: `../../apps/web/src/ui/print/PrintStudio.tsx`, `../../services/print-agent/src/photomaster_print/imaging/preview.py`, `../../services/print-agent/src/photomaster_print/jobs.py`, `../../services/print-agent/src/photomaster_print/api/routes.py`, and `../../services/print-agent/src/photomaster_print/storage.py`.
- [Microsoft Print Schema](https://learn.microsoft.com/en-us/windows/win32/printdocs/printschema), checked 2026-12-31.
- [Microsoft Print Spooler API Functions](https://learn.microsoft.com/en-us/windows/win32/printdocs/printing-and-print-spooler-functions), checked 2026-12-31.
- [Microsoft SetJob function](https://learn.microsoft.com/en-us/windows/win32/printdocs/setjob), checked 2026-12-31.
- [Epson: Select Basic Options](https://files.support.epson.com/htmldocs/r3000_/r3000_00ug/print_comp.4.4.html), checked 2026-12-31.
- [Epson: Making Settings on the Main Menu](https://files.support.epson.com/htmldocs/r800__/r800__rf/softw_2.htm), checked 2026-12-31.
