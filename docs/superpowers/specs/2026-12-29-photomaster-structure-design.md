# PhotoMaster folder structure design

## Intent

Reorganize the repository so the website has one clear home and a local Python print-service foundation has its own home, without losing the currently working website, CLI, MCP server, or their tests. This is a structure and migration change; it does not implement printer discovery, a network API, Python photo processing, or actual print submission.

## Goals

- Keep all website source, static assets, site-generation scripts, and browser tests together under `apps/web/`.
- Keep the existing Node CLI and MCP entry points usable, with their Node-specific adapters under `tools/node-tools/`.
- Add a separate, Windows-first Python package foundation under `services/print-agent/`.
- Preserve one root JavaScript dependency installation and existing root developer commands where practical.
- Keep current photo behavior and public site deployment unchanged.

## Non-goals and anti-goals

- No new Python HTTP endpoints, printer-driver calls, or image-processing behavior in this change.
- No migration of existing photo-processing behavior from TypeScript to Python and no duplicate TypeScript core package.
- No Vercel-hosted Python backend; the future printer service is intended to run on the user's own computer.
- No changes to photo rules, output behavior, privacy policy, preset data, or website design.
- No deletion of CLI/MCP functionality or generated/public assets.

## Constraints

- The existing website is a Vite/React static build deployed through Vercel.
- Browser behavior and the Node CLI/MCP currently use the same TypeScript core. Preserve that implementation rather than duplicating or rewriting it in this structural migration.
- Site output remains in the repository-root `dist/` directory, and the root remains the Vercel project root.
- Root package-manager commands remain the supported developer interface.
- The new Python service targets Windows first, but its package boundary should allow future platform-specific printer adapters.
- Photo data remains local to the user's device; this change adds no upload, analytics, or external service.

## Approaches considered

1. **Keep the current flat layout and add only `services/print-agent/`.** Lowest migration risk, but it does not give the frontend the single clear folder requested.
2. **Move the website and its related scripts/tests under `apps/web/`, keep Node-only adapters under `tools/node-tools/`, and add a local Python package under `services/print-agent/`.** Chosen. It makes ownership and runtime boundaries visible while retaining the current root install, command wrappers, Vercel deployment, and TypeScript behavior.
3. **Convert the repository into independently installed/published packages and migrate photo processing to Python.** Rejected for this change: it expands scope, changes runtime behavior, and is not needed to establish the requested folder boundaries.

## Chosen structure

```text
PhotoMaster/
├─ apps/
│  └─ web/
│     ├─ public/
│     ├─ src/                    # Existing frontend source and its TypeScript photo core
│     ├─ scripts/                # Prerendering, SEO, icons, social-card tooling
│     ├─ tests/                  # Existing core/interface and browser tests
│     ├─ index.html
│     └─ vite.config.ts
├─ tools/
│  └─ node-tools/
│     └─ src/                    # Existing Node CLI/MCP adapters
├─ services/
│  └─ print-agent/
│     ├─ src/photomaster_print/  # Python package boundary, ready for later implementation
│     ├─ tests/
│     ├─ pyproject.toml
│     └─ README.md
├─ docs/
├─ scripts/                      # Stable root CLI/MCP launch wrappers
├─ package.json
├─ tsconfig.json
├─ playwright.config.ts
└─ vercel.json
```

The existing TypeScript core remains physically inside the website application; there is no new shared package. The Node CLI/MCP adapters may continue importing that existing core so their outputs do not diverge during this migration.

## Migration and verification

Move the current `src/`, `public/`, site scripts, and tests into the web application. Relocate Node-only adapters separately and update imports, launchers, root scripts, TypeScript/Vite/Playwright configuration, and documentation. Keep root wrappers and build output paths stable. Add only Python package metadata, an importable package root, and service documentation; do not imply that printing works until the API and Windows printer adapter are implemented.

Verify the root typecheck, unit/interface tests, production build and prerender, existing CLI/MCP wrapper behavior, and browser end-to-end suite. Verify the Python package can be imported without adding runtime dependencies. The final tree must not leave stale source paths in active scripts, tests, or developer documentation.
