---
title: Printer Controls and Page Setup
version: 1.0
date_created: 2026-12-31
tags: [design, print-agent, printer-settings]
---

# Introduction

This specification defines capability-aware print controls for Print Studio. It covers backlog tasks 1, 5–7, 9–10, and 12: print quality, borderless expansion, high-speed printing, color mode, margins, orientation, and copies.

## 1. Purpose & Scope

The audience is the Print Studio and local Print Agent implementer. The goal is to expose familiar printer settings without claiming that a printer supports a feature it cannot apply.

The implementation remains local to the browser and Windows Print Agent. It must not change system-wide printer defaults, send photos to a remote service, or edit the face. The current manual Portrait/Landscape control and one-photo preview are baselines; this specification adds automatic orientation and completes capability-aware controls.

## 2. Definitions

- **Driver capability**: A setting and its available values reported by the selected printer driver for the selected paper and media.
- **Borderless expansion**: Extra image printed beyond the physical paper edge so a small alignment error does not leave a white border.
- **Hard margin**: The part of a physical page a printer cannot mark, even when the application requests zero margins.
- **Driver default**: The currently selected printer driver's value when PhotoMaster has not selected an override.
- **DEVMODE**: The Windows structure used to describe print-device settings, including supported orientation, color, and copy values.

## 3. Requirements, Constraints & Guidelines

- **REQ-001**: Discover settings for the selected printer and current media through Windows PrintCapabilities/PrintTicket or the driver's reported capabilities. Re-query or invalidate dependent values when printer, paper, or media changes.
- **REQ-002**: Offer **Standard** and **High** quality labels only when driver-reported options can be mapped to those meanings without guessing. Otherwise show the driver's own quality labels and values. Do not invent a DPI or quality mode. Keep the driver's current default when no override is selected.
- **REQ-003**: Show a **High speed / bidirectional** toggle only when the driver exposes a setting that controls it. Preserve the driver's default initially and state that enabling it may increase speed while reducing output quality.
- **REQ-004**: Offer **Color** and **Black and white** only when the driver reports both modes. Keep color processing driver-managed, consistent with the current Print Agent contract. Do not perform a second grayscale or color conversion in PhotoMaster.
- **REQ-005**: Offer borderless printing only when the selected paper/media combination is supported and the active GDI print path can apply the driver setting. Expose the driver's supported expansion values. If the driver exposes minimum/middle/maximum levels, present those levels; use the middle level as the initial expansion only when it matches the driver default. Display a millimetre amount only when the driver reports a physical amount. The preview must show the expected image overrun and any area cut off by the paper edge.
- **REQ-006**: Provide a linked four-side margin control in millimetres, with an option to unlink sides. Default all sides to 0 mm to preserve current full-page placement. Respect and display driver-reported hard margins; if they are unavailable, warn that the printer may clip content rather than inventing a printable area.
- **REQ-007**: Offer **Auto**, **Portrait**, and **Landscape** orientation. Manual values override Auto. For a single photo, Auto chooses the orientation that maximizes visible image area under the selected fit mode; ties resolve to Portrait. Keep the selected physical paper size unchanged while swapping its oriented width and height.
- **REQ-008**: Provide a per-job copies control from 1 through 99, default 1. Reject non-integer, zero, negative, and over-limit values with a visible validation message. Use driver-native copy handling when supported; otherwise submit repeated pages as one logical PhotoMaster job. Do not create one independent spooler job per copy.
- **REQ-009**: Any changed setting invalidates the current preview. Printing remains unavailable until a preview for the exact effective settings is ready.
- **CON-001**: Never expose a feature based solely on a vendor-independent assumption. Vendor-specific features may be exposed only when the selected driver reports them and PhotoMaster can apply them.
- **CON-002**: Never silently replace an unsupported user selection with a different value. Return a clear unsupported-setting error and preserve the last valid settings.
- **GUD-001**: Persist printer defaults and media choices per printer; treat copies as a job-level value. Do not modify global Windows printer defaults.
- **GUD-002**: If a control is unsupported, hide or disable it with a plain explanation and leave the driver's current default in effect.

## 4. Interfaces & Data Contracts

The existing `PrintSettings` and `PrinterCapabilities` contracts are in `services/print-agent/src/photomaster_print/models.py`. Extend them through typed fields and capability descriptions for orientation mode, margins, color mode, high-speed mode, borderless expansion, and copies. Each setting must have an explicit supported-values representation; raw vendor labels must remain distinguishable from PhotoMaster's mapped labels.

The UI may show only options returned by the local agent. The API must validate values against the same printer/media capability snapshot used for the job. The exact same resolved settings must be passed to preview and print composition.

## 5. Acceptance Criteria

- **AC-001**: Given a driver with recognizable Standard and High modes, when its capabilities load, then both choices are shown with the driver's underlying values.
- **AC-002**: Given a driver with unmappable quality labels, when settings load, then the UI shows the reported labels and does not invent Standard/High.
- **AC-003**: Given a driver without high-speed support, when settings load, then no high-speed toggle is offered and the driver default remains selected.
- **AC-004**: Given a color-capable printer, when settings load, then Color and Black and white are selectable; a monochrome-only printer does not show a color selector.
- **AC-005**: Given unsupported borderless printing or expansion, when the user selects it, then the job is rejected before queueing with a specific message and the previous valid settings remain.
- **AC-006**: Given known hard margins, when the preview renders, then it shows the configured margins and unprintable area; unknown hard margins produce a clipping warning.
- **AC-007**: Given a landscape-oriented photo and Auto orientation, when settings are resolved, then the orientation that maximizes visible image area is selected; an equal result resolves to Portrait.
- **AC-008**: Given a copy count of 3, when the job is submitted, then one logical job produces three copies; invalid counts are rejected before submission.
- **AC-009**: Given any print setting changes while preview is pending, when the user attempts to print, then submission remains disabled until the matching preview finishes.

## 6. Test Automation Strategy

- **Test Levels**: Unit tests for mapping, validation, margin geometry, orientation, and copies; API tests for invalid and unsupported settings; UI tests for capability-gated controls and preview invalidation; end-to-end tests with a fake local agent.
- **Test Data Management**: Use synthetic images and mocked printer capability responses. Never require a physical print for automated tests.
- **Windows Acceptance**: Manually verify capability discovery and actual output on representative Windows 10/11 printers, including one printer without borderless or color support.
- **Coverage Requirements**: No numeric coverage target. Every requirement above needs at least one focused regression test.
- **Performance Testing**: Verify that preview regeneration remains responsive with the largest image/layout sizes already accepted by the Print Agent.

## 7. Rationale & Context

Microsoft Print Schema provides PrintCapabilities and PrintTicket for expressing device capabilities and job preferences, while allowing vendor extensions. Epson driver documentation demonstrates familiar controls for quality, color, bidirectional high speed, borderless expansion levels, and a pre-print preview. However, the available controls depend on media and the installed driver. Therefore PhotoMaster uses capability discovery rather than a universal list of assumed settings.

The current Windows adapter can enumerate paper, media, and quality values, but the service deliberately disables borderless because the GDI path cannot apply it. That safety gate must remain until the complete print path supports the option.

## 8. Dependencies & External Integrations

### External Systems
- **EXT-001**: Windows Print Spooler and selected printer driver; capability discovery and job-specific setting application.

### Third-Party Services
- **SVC-001**: None. Printing and preview remain on-device.

### Infrastructure Dependencies
- **INF-001**: Existing loopback Print Agent, local state store, and authenticated UI-to-agent API.

### Data Dependencies
- **DAT-001**: Driver-reported capabilities for the selected printer, paper, and media.

### Technology Platform Dependencies
- **PLT-001**: Windows printing APIs and GDI path already used by the Print Agent.

### Compliance Dependencies
- **COM-001**: Preserve PhotoMaster's independence and privacy statements; do not describe driver settings as a guarantee of accepted output.

## 9. Examples & Edge Cases

- A printer reports only `Draft`, `Normal`, and `Photo`; show these names rather than guessing which is Standard or High.
- A printer advertises borderless in raw capabilities but the active GDI path cannot apply it; keep the PhotoMaster control unavailable.
- A zero-margin layout on a non-borderless printer may be clipped by hard margins; show the printable-area warning in preview and do not silently add margins.
- Square paper has no meaningful portrait/landscape difference; keep the physical dimensions square and resolve Auto deterministically.
- A driver rejects a requested value after capability discovery; show the failure and do not mark the job as queued.

## 10. Validation Criteria

- All 8 user-facing settings are capability-gated and have explicit validation.
- Preview and print use identical effective settings.
- Unsupported values cannot be saved or queued.
- The GDI path never claims borderless or expansion support until it can apply and preview those settings.
- Automated tests pass with mocked driver capabilities; physical output is checked manually.

## 11. Related Specifications / Further Reading

- Backlog: `../tasks.md` tasks 1, 5–7, 9–10, and 12.
- Workspace references: `../../services/print-agent/src/photomaster_print/models.py`, `../../services/print-agent/src/photomaster_print/printers/windows.py`, `../../services/print-agent/src/photomaster_print/printers/gdi.py`, and `../../apps/web/src/ui/print/PrintStudio.tsx`.
- [Microsoft Print Schema](https://learn.microsoft.com/en-us/windows/win32/printdocs/printschema), checked 2026-12-31.
- [Microsoft DEVMODEW](https://learn.microsoft.com/en-us/windows/win32/api/wingdi/ns-wingdi-devmodew), checked 2026-12-31.
- [Epson: Select Basic Options](https://files.support.epson.com/htmldocs/r3000_/r3000_00ug/print_comp.4.4.html), checked 2026-12-31.
- [Epson: Making Settings on the Main Menu](https://files.support.epson.com/htmldocs/r800__/r800__rf/softw_2.htm), checked 2026-12-31.
