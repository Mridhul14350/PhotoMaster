# PhotoMaster Print Agent

The local Print Agent serves the Print Studio API on loopback, reads selected
photos from Print Studio on the same device, discovers installed printers, and
submits jobs through Windows GDI. Photos and other user data remain on the
device; the agent does not transmit them to a remote service or add analytics.

## Development setup

Python 3.10 or later is required. From this directory, install the package and
its test dependencies with:

```powershell
python -m pip install -e ".[test]"
```

On Windows, the platform-specific `pywin32` dependency is installed with the
package. The service does not access printer drivers just by being installed
or imported.

Run the package tests with:

```powershell
$env:PYTHONPATH = "src"
python -m unittest discover -s tests -v
```

## Commands

```powershell
$env:PHOTOMASTER_PRINT_TOKEN = python -c "import secrets; print(secrets.token_urlsafe(32))"
$env:PHOTOMASTER_PRINT_TOKEN
python -m photomaster_print serve --allow-dev-origin
```

The first command creates a high-entropy token in the current PowerShell
session; copy its displayed value into Print Studio with the API URL printed
when the agent starts. The agent requires at least 32 visible ASCII characters,
stores only a SHA-256 digest in memory, and never prints the token. The token
stays valid until the agent process exits.

The agent binds only to `127.0.0.1` and chooses an available port. Use the
printed `http://127.0.0.1:<port>` URL in Print Studio. The production origin
`https://photomaster.example` is allowed by default. The example uses
`--allow-dev-origin` to allow only the exact local development origin
`http://127.0.0.1:4319`; it does not allow arbitrary origins.

### VS Code launch

Create a high-entropy token with
`python -c "import secrets; print(secrets.token_urlsafe(32))"` and put it in
the root `.env` file as `PHOTOMASTER_PRINT_TOKEN=<your-token>`. The root
`.env` is ignored by Git. In VS Code, choose **PhotoMaster: UI + Print Agent**
in Run and Debug. It starts the agent and Vite, then opens Print Studio. Use
the API URL printed by the agent and the same token in Print Studio.

The old browser-launch protocol is no longer installed or used. If a previous
version registered it, remove that exact per-user registration once with:

```powershell
python -m photomaster_print uninstall-protocol
```

Cleanup touches only `HKCU\Software\Classes\photomaster-print`, and refuses to
remove a registration or extra registry data that does not exactly match the
previous PhotoMaster handler. Importing the package or running `serve` does
not access or modify the Windows registry.

## Local data and support

Printer settings and print history are stored under
`%LOCALAPPDATA%\PhotoMaster\PrintAgent\state.sqlite3`. Photos are opened from
their original local paths by the CLI. In Print Studio, choose a photo with
the browser's file picker; its bytes are sent to the loopback agent and kept
in an agent-managed temporary directory for preview and printing. Image IDs
expire after 30 minutes; expired copies are removed when next accessed, and
the temporary directory is cleaned when the agent exits. Photos stay on the
device and are never sent to a remote service. Supported formats are JPEG,
PNG, and TIFF at 8-bit or 16-bit depth, subject to the image-size limits
enforced by the agent. RAW decoding is not supported.

For this vertical slice, color management is driver-managed. ICC conversion,
soft-proofing, monitor profiling, gamut analysis, saved presets, test targets,
and packaging are not implemented. Printer capabilities are reported from the installed driver, but the public
capabilities describe only what the agent's print path can apply. Borderless
printing is available only when the driver reports a paper/media-specific
option with an explicit expansion amount and Windows PrintTicket can apply
that exact option to the active GDI job. Unsupported or ambiguous options stay
unavailable; no expansion amount is inferred. The preview illustrates the
reported overrun and crops edge content at the paper boundary, but cannot
guarantee the printer's physical edge clipping or output quality. Driver
behavior must be verified manually on the target printer before relying on
borderless output.

## Manual Windows acceptance checklist

Complete these checks manually on Windows 10 and Windows 11; automated tests
do not perform registry changes or physical printing:

- Run `serve` with a generated `PHOTOMASTER_PRINT_TOKEN`; confirm it reports a
  loopback API URL and the exact allowed origin without printing the token.
- In Print Studio, enter the API URL and matching token; reload the tab to
  confirm it reconnects, then Disconnect. Do not select a photo or queue a job
  for this connection check.
- Confirm installed printer names and driver-reported paper, media, and
  quality options; use the browser file picker to select JPEG, PNG, and TIFF
  files and confirm each appears in the preview.
- With an operator present, submit a test photo and request cancellation of a
  second cancellable job; confirm each terminal status and local log reflect
  the driver's actual outcome, including whether cancellation was acknowledged.
- With a queued test job, use the PhotoMaster print queue to pause, resume, and
  cancel it; confirm only that job changes in Windows. If the spooler no longer
  reports a mapped job or rejects a control, the queue must show an unknown
  state rather than claiming success.
- Treat `JOB_STATUS_COMPLETE` as transfer completion, not finished printing.
  Report a submitted job as completed only when the spooler reports
  `JOB_STATUS_PRINTED`; otherwise keep its state unknown.
- Run `uninstall-protocol` and verify only this package's per-user registration
  was removed.
