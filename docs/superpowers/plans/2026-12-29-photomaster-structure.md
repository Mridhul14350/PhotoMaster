# PhotoMaster Structure Migration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Reorganize PhotoMaster into a web app, Node tools, and Windows-first Python print-service foundation while preserving current behavior and root workflows.

**Architecture:** Move the current website source, static files, site scripts, and tests into `apps/web/`. Keep the existing Node CLI/MCP adapters in `tools/node-tools/`, importing the current TypeScript core from the web app rather than introducing a separate package or duplicating image logic. Add only Python package metadata, an importable package root, and service documentation under `services/print-agent/`.

**Tech Stack:** React, Vite, TypeScript, pnpm, Playwright, Node.js CLI/MCP, Python 3, setuptools, unittest.

**Spec:** `docs/superpowers/specs/2026-12-29-photomaster-structure-design.md`

## Global Constraints

- "The existing website is a Vite/React static build deployed through Vercel."
- "Browser behavior and the Node CLI/MCP currently use the same TypeScript core. Preserve that implementation rather than duplicating or rewriting it in this structural migration."
- "Site output remains in the repository-root `dist/` directory, and the root remains the Vercel project root."
- "Root package-manager commands remain the supported developer interface."
- "The new Python service targets Windows first, but its package boundary should allow future platform-specific printer adapters."
- "Photo data remains local to the user's device; this change adds no upload, analytics, or external service."
- Do not implement printer discovery, a network API, Python photo processing, or actual print submission in this pass.

## Review Focus

- Vite SSR must resolve the moved app modules while prerendering all pages and generated data; verify with `pnpm build`.
- Browser tests dynamically import `/src/...` modules from the Vite origin; verify with `pnpm test:e2e`.
- Root CLI and MCP wrappers must still work when invoked from outside the repository root; verify with the real process tests in `interfaces.test.ts`.
- Build/prerender output must remain in root `dist/` for the unchanged Vercel project root; verify `pnpm build` and inspect generated root output.
- Python package import must work without printer hardware or third-party runtime dependencies; verify with the service package unittest.

---

### Task 1: Move the website into `apps/web`

**Files:**
- Move: `src/` to `apps/web/src/`
- Move: `public/` to `apps/web/public/`
- Move: `tests/core/` and `tests/e2e/` to `apps/web/tests/core/` and `apps/web/tests/e2e/`
- Move: `index.html` to `apps/web/index.html`
- Move: `vite.config.ts` to `apps/web/vite.config.ts`
- Move: site scripts `scripts/indexnow.ts`, `scripts/make-icons.ts`, `scripts/make-og.ts`, `scripts/prerender.ts`, `scripts/seo-audit.ts`, and `scripts/lib/` to `apps/web/scripts/`
- Keep: `scripts/photomaster` and `scripts/photomaster-mcp` at the repository root as stable wrappers
- Modify: root `package.json`, `tsconfig.json`, and `playwright.config.ts` for the moved web/test paths and root build output
- Modify: test fixture paths that resolve demo assets from the repository working directory
- Create: `apps/web/tests/core/site-scripts.test.ts` to ensure moved site tools resolve root-installed fonts

**Interfaces:**
- Consumes: Current Vite/React app, static assets, site scripts, and root package commands.
- Produces: Website sources and site-generation tooling rooted at `apps/web/`; root `pnpm dev`, `pnpm build`, and `pnpm preview` continue to work and build to root `dist/`.

- [ ] **Step 1: Record and run baseline web checks** — run the existing typecheck, unit tests, and build before moving files; preserve any baseline failure separately from migration regressions.
- [ ] **Step 2: Relocate the web application, its tests, and site-owned scripts/assets** — preserve internal relative imports where possible; configure Vite's root as `apps/web/` and its build output as repository-root `dist/`.
- [ ] **Step 3: Update root commands, test configuration, and prerender setup** — keep the root package scripts as the supported interface; point test runners at `apps/web/tests/`, make Playwright keep artifacts under root `test-results/`, and make prerender load the moved app and write to root `dist/`.
- [ ] **Step 4: Verify the moved web app** — run `pnpm typecheck`, the focused web/core tests (analysis, demo, encode, geometry, presets, and site-scripts), and `pnpm build`; expect all focused tests and typecheck to pass, with prerendered pages in root `dist/`. The full unit suite is recorded separately because its Windows wrapper-launch and symlink-permission failures were present before changes.

### Task 2: Relocate Node CLI and MCP adapters

**Files:**
- Move: `apps/web/src/node/` to `tools/node-tools/src/`
- Modify: `tools/node-tools/src/analysis.ts`, `tools/node-tools/src/cli.ts`, `tools/node-tools/src/mcp.ts`, and `tools/node-tools/src/operations.ts` imports as required
- Modify: root `scripts/photomaster`, `scripts/photomaster-mcp`, `package.json`, and `tsconfig.json`
- Keep: The existing TypeScript core under `apps/web/src/core/`; do not create a shared package or copy core files

**Interfaces:**
- Consumes: Website-owned TypeScript core at `apps/web/src/core/` and the existing root Node dependencies.
- Produces: Node CLI/MCP implementations in `tools/node-tools/src/`; root wrapper commands and `pnpm cli`/`pnpm mcp` continue to run.

- [ ] **Step 1: Run existing real CLI/MCP interface tests** — capture baseline behavior before relocating adapters.
- [ ] **Step 2: Move the Node adapters and update imports and launchers** — wrappers continue resolving the repository root independent of the caller's working directory.
- [ ] **Step 3: Run targeted Node interface tests** — run `interfaces.test.ts` and `node.test.ts`; expect the real CLI and stdio MCP scenarios to pass with the same outputs and error behavior.

### Task 3: Update test paths and repository documentation

**Files:**
- Modify: test imports to use the relocated Node adapters in `tools/node-tools/src/`
- Modify: root `package.json`, `tsconfig.json`, and `playwright.config.ts` only as needed after the Node-tool move
- Modify: `README.md`, `AGENTS.md`, and `docs/agent-guide.md` references to moved source/scripts
- Keep: Test results under root `test-results/`; keep the current test coverage and test count intact

**Interfaces:**
- Consumes: Relocated web sources and Node tools.
- Produces: Web-owned regression suites and accurate root developer documentation.

- [ ] **Step 1: Update Node-adapter test imports after their move** — preserve Vite-origin `/src/...` browser imports and root CLI wrapper paths.
- [ ] **Step 2: Update repository guidance and usage documentation** — change source and site-script references while keeping command examples valid from the repository root.
- [ ] **Step 4: Run the complete root checks** — run `pnpm typecheck`, `pnpm test`, `pnpm build`, and `pnpm test:e2e`; expect each to pass, the build output to remain in root `dist/`, and Playwright artifacts in root `test-results/`.

### Task 4: Add the Python print-agent package foundation

**Files:**
- Create: `services/print-agent/pyproject.toml`
- Create: `services/print-agent/README.md`
- Create: `services/print-agent/src/photomaster_print/__init__.py`
- Create: `services/print-agent/tests/test_package.py`

**Interfaces:**
- Consumes: Python standard library only for this foundation.
- Produces: An importable `photomaster_print` package with Windows-first scope and documented future API, application, imaging, and printer-adapter boundaries. No API or printing behavior is exposed yet.

- [ ] **Step 1: Write `test_package.py`** — assert the package imports and exposes its declared version without requiring a printer or third-party runtime package.
- [ ] **Step 2: Run the focused unittest before adding the package** — expect import failure because `photomaster_print` does not yet exist.
- [ ] **Step 3: Add package metadata, minimal package initializer, and service README** — describe the local-only service boundary and make clear that API/driver integration is future work.
- [ ] **Step 4: Run the focused unittest** — set `PYTHONPATH` to `services/print-agent/src` and run `python -m unittest discover -s services/print-agent/tests -v`; expect the package import/version test to pass.

## Final Acceptance

- The web application is under `apps/web/`, Node CLI/MCP adapters are under `tools/node-tools/`, and the Python package foundation is under `services/print-agent/`.
- Root pnpm commands, Vercel root deployment assumptions, CLI/MCP wrappers, and the current browser and Node test behavior remain intact.
- No printer API, driver invocation, or Python image-processing implementation is claimed or introduced.
