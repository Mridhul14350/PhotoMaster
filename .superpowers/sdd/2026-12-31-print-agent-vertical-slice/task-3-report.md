# Task 3 report — local persistence and Windows printer adapter

Implemented SQLite persistence at `%LOCALAPPDATA%\PhotoMaster\PrintAgent\state.sqlite3`, capability-validated printer settings, and a lazily loaded Windows `win32print` adapter. Print logs retain insertion order and store only an image filename; unknown paper geometry remains `null`. Automated adapter tests use injected Win32 and printer fakes.

## Rulings

- Print logs use insertion order because the shared `PrintLogEntry` contract and task brief specify no display sort. Cost if wrong: a caller expecting newest-first must reverse the returned list.
- Driver-reported resolution pairs are represented as `quality_levels` options because `PrinterCapabilities` in `models.py` has no separate resolution field. Cost if wrong: a consumer may interpret DPI choices as quality names.
- `WindowsPrinterAdapter.apply_settings` caches app-level settings and does not change global Windows printer defaults. Cost if wrong: later GDI job submission must apply the persisted settings per job rather than rely on printer-wide defaults.
- No borderless support is advertised because the generic driver capability API has no reliable borderless field for this contract; unsupported/unknown borderless requests are rejected. Cost if wrong: a driver-specific borderless feature remains unavailable in this slice.

## Test commands and outcomes

- RED: `Set-Location services\print-agent; $env:PYTHONPATH = "src"; python -m unittest discover -s tests -p "test_storage.py" -v; python -m unittest discover -s tests -p "test_printers.py" -v` — expected initial failure: the new `photomaster_print.storage` and `photomaster_print.printers` modules were not yet present (`ModuleNotFoundError`).
- RED: `Set-Location services\print-agent; $env:PYTHONPATH = "src"; python -m unittest discover -s tests -p "test_storage.py" -v` — the path-privacy regression test failed before sanitization: `AssertionError: 'C:\\Users\\private\\photo.jpg' != 'photo.jpg'`.
- RED: `Set-Location services\print-agent; $env:PYTHONPATH = "src"; python -m unittest discover -s tests -p "test_printers.py" -v` — exact geometry test failed before validation was tightened: `AssertionError: AgentError not raised` for 101.601 mm vs 101.6 mm.
- RED: `Set-Location services\print-agent; $env:PYTHONPATH = "src"; python -m unittest discover -s tests -p "test_printers.py" -v` — injected Windows default-resolution test failed before mapping DEVMODE DPI values to reported resolution options: `AgentError: The printer driver did not report complete default settings.`
- PASS: `Set-Location services\print-agent; $env:PYTHONPATH = "src"; python -m unittest discover -s tests -p "test_storage.py" -v` — `Ran 5 tests ... OK`.
- PASS: `Set-Location services\print-agent; $env:PYTHONPATH = "src"; python -m unittest discover -s tests -p "test_printers.py" -v` — `Ran 11 tests ... OK (skipped=1)`.
- PASS: `Set-Location services\print-agent; $env:PYTHONPATH = "src"; python -m unittest discover -s tests -v` — `Ran 35 tests ... OK (skipped=1)`.
- PASS: `node C:\Users\Mridhul\.copilot\skills\da-verify\scripts\run-checks.mjs --stage fast` — `PASS typecheck: npm run typecheck --silent`; `RESULT: pass (stage fast)`. Lint was not configured.
- The Windows dependency check was skipped with reason: `Windows adapter hardware check skipped: pywin32 is unavailable; injected fake-adapter tests cover printer service behavior.` No physical print or protocol registration was run.

## Fix-loop round 1 — borderless capability

The original adapter hardcoded `supports_borderless=False`; this caused a supported option to be hidden and rejected. Microsoft documents a generic driver capability route outside `DeviceCapabilities`: `PTGetPrintCapabilities` returns Print Schema XML, and the PrintTicket API exposes `PageBorderlessFeature`. The Windows adapter now uses `PTOpenProvider` / `PTGetPrintCapabilities` from `prntvpt.dll`, reads the returned `IStream` as XML, and sets support only when the `PageBorderless` feature explicitly contains the `Borderless` option. Missing, malformed, unsupported, or failed capability responses remain `False`. No Windows defaults are changed.

Evidence:
- Microsoft Print Ticket API: https://learn.microsoft.com/en-us/windows/win32/printdocs/print-ticket-api-functions
- `PTGetPrintCapabilities` returns capabilities formatted in XML Print Schema: https://learn.microsoft.com/en-us/windows/win32/api/prntvpt/nf-prntvpt-ptgetprintcapabilities
- The Windows PrintTicket API exposes `PageBorderlessFeature`: https://learn.microsoft.com/en-us/uwp/api/windows.graphics.printing.printticket.printticketcapabilities.pageborderlessfeature

Test-first evidence:
- RED: `Set-Location services\print-agent; $env:PYTHONPATH = "src"; python -m unittest discover -s tests -p "test_printers.py" -v` — injected explicit borderless capability test failed with `TypeError: WindowsPrinterAdapter.__init__() takes from 1 to 3 positional arguments but 4 were given`.
- PASS: same command — `Ran 14 tests ... OK (skipped=1)`. Covers explicit `Borderless`, driver-reported `None`, and unavailable capability data.
- PASS: `node C:\Users\Mridhul\.copilot\skills\da-verify\scripts\run-checks.mjs --stage fast` — `PASS typecheck: npm run typecheck --silent`; `RESULT: pass (stage fast)`.
- Native PrintTicket querying was not exercised against a real printer because pywin32/printer hardware is unavailable here; injected query responses verify parsing and conservative fallback. No real print was run.
