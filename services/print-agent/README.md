# PhotoMaster print agent

This is the package foundation for a future local, Windows-first print service. It currently exposes no API, image processing, printer discovery, driver integration, or print submission.

Future responsibilities should stay separated:

- `api`: a local interface for the website, with a defined origin and request boundary.
- `application`: print-job validation and orchestration independent of transport and printer vendors.
- `imaging`: Python-side image processing, if introduced.
- `printers`: platform-specific adapters, starting with Windows printer drivers.

Keep photo data on the user's device. This service must not upload photos or add analytics. Do not start a network listener or interact with printer drivers until those interfaces are implemented and covered by tests.

## Development

The package has no runtime dependencies beyond Python's standard library. From this directory, install it with `python -m pip install -e .`. Run the package test with:

```powershell
$env:PYTHONPATH = "src"
python -m unittest discover -s tests -v
```
