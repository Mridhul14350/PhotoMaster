# PhotoMaster Print Agent

The local Print Agent serves the Print Studio API on loopback, reads selected
photos locally, discovers installed printers, and submits jobs through Windows
GDI. Photos and other user data remain on the device; this service does not
upload photos or add analytics.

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
python -m photomaster_print serve
python -m photomaster_print install-protocol
python -m photomaster_print uninstall-protocol
python -m photomaster_print --launch-uri "<protocol URI>"
```

`photomaster-print serve` starts the local API for diagnostics without issuing
a handoff. A protocol launch validates the registered `photomaster-print://`
URI, starts the API, creates one short-lived in-memory handoff, and opens only
`https://photomaster.example/print-studio/` with the handoff fragment.
Production UI launch requires that canonical public origin. The local API binds
only `127.0.0.1` on an operating-system-assigned ephemeral port and permits
only the exact origin `https://photomaster.example`.

Protocol registration and removal are explicit commands and affect only the
current user's `HKCU\Software\Classes\photomaster-print` key. Importing the
package or running `serve` does not access or modify the Windows registry.
Registration refuses to overwrite a registration it does not own; removal
refuses to delete a registration or additional registry data it does not own.

## Local data and support

Printer settings and print history are stored under
`%LOCALAPPDATA%\PhotoMaster\PrintAgent\state.sqlite3`. Photos are opened from
their original local paths and are not copied to a remote service. Supported
formats are JPEG, PNG, and TIFF at 8-bit or 16-bit depth, subject to the
image-size limits enforced by the agent. RAW decoding is not supported.

For this vertical slice, color management is driver-managed. ICC conversion,
soft-proofing, monitor profiling, gamut analysis, saved presets, test targets,
and packaging are not implemented. Printer capabilities are reported from the
installed driver, but the public capabilities describe only what the agent's
print path can apply. Although some drivers advertise borderless printing, this
GDI path cannot apply that option through a supported mechanism, so the agent
reports `supportsBorderless: false` and rejects borderless settings before
saving or queueing. Borderless printing is unavailable even when a driver
advertises it.

## Manual Windows acceptance checklist

Complete these checks manually on Windows 10 and Windows 11; automated tests
do not perform registry changes or physical printing:

- Install the package, run `serve`, and confirm the status shows loopback and
  the exact production origin without exposing a handoff or session token.
- From Print Studio at the canonical public origin, connect through the
  registered protocol and confirm the browser returns to the canonical
  `/print-studio/` URL.
- Confirm installed printer names and driver-reported paper, media, and
  quality options; select a local JPEG, PNG, and TIFF for preview.
- With an operator present, submit a test photo and request cancellation of a
  second cancellable job; confirm each terminal status and local log reflect
  the driver's actual outcome, including whether cancellation was acknowledged.
- Run `uninstall-protocol` and verify only this package's per-user registration
  was removed.
