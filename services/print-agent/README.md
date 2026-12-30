# PhotoMaster Print Agent

The local Print Agent package provides shared API contracts for the planned
Windows print service. It does not yet expose an API, process images, discover
printers, or submit print jobs. Photos and other user data remain on the
device; this service does not upload data or add analytics.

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

## Planned commands

Later implementation work will add explicit commands to run the local agent
(`python -m photomaster_print serve`) and to register or remove the
`photomaster-print` protocol for the current Windows user
(`python -m photomaster_print install-protocol` and
`python -m photomaster_print uninstall-protocol`). These commands are not
available yet; installing this package does not start a listener or modify
Windows protocol registration. A later CLI will also accept
`python -m photomaster_print --launch-uri <uri>` for protocol launches.
