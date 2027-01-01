# Print Agent shared-token connection

Status: awaiting user approval.

## Intent

Replace the fragile browser-launched protocol and rendezvous handoff with an
explicit, pasteable connection. The user starts the Windows Print Agent in a
terminal, copies its loopback API URL, and enters that URL and a shared
connection token in Print Studio. Print Studio should restore that connection
after a page refresh. This is intended to make connection setup and failures
easier to understand and debug.

## Goals

- Start the agent independently with `python -m photomaster_print serve`.
- Require a high-entropy token from `PHOTOMASTER_PRINT_TOKEN`; fail closed if it
  is absent or too short.
- Keep binding to `127.0.0.1` and report the exact API URL at startup.
- Give Print Studio explicit API URL and password-style token fields and a
  direct Connect action.
- Send the token as a Bearer credential for API requests. Persist the URL and
  token in per-tab `sessionStorage` so a refresh can reconnect; do not put them
  in URLs, logs, or error messages. Provide an explicit Disconnect action that
  clears the stored values.
- Do not expire the configured token while the agent process is running. It
  therefore remains usable for at least six hours unless the process stops or
  the environment token is changed.
- Preserve exact-origin CORS checks for the production site and the explicitly
  supported local development origin.
- Make connection checks read-only: connecting must not select a photo or
  submit a print job.
- Remove the custom-protocol launch and rendezvous flow, including its
  temporary ticket/session exchange.

## Non-goals and constraints

- No remote service, photo upload, analytics, or external credentials.
- Do not bind the agent to a LAN interface or accept arbitrary origins.
- Do not store the shared token in `localStorage` or any shared/server storage.
- The token is a local shared secret, not transport encryption. Bind to loopback
  and enforce origin and Bearer checks; protect the token in the terminal and
  browser. `sessionStorage` is accessible to scripts running in the page and
  lasts for that tab until it is closed or the user disconnects.
- Direct browser access to loopback may still be subject to browser local
  network permission. The token flow cannot bypass that browser policy, so the
  attached browser must be tested after implementation.

## Approaches considered

1. **Shared bearer token (selected in conversation):** configure the agent
   through `PHOTOMASTER_PRINT_TOKEN`; enter the startup URL and same token in
   Print Studio. The agent authorizes requests directly against the configured
   secret. This removes the protocol handoff and exchange machinery and is the
   simplest path to diagnose.
2. **Pairing code exchange:** enter a code and URL, then exchange the code for
   a temporary API session. This shortens credential exposure but keeps an
   exchange/session protocol and adds state and debugging steps.
3. **Keep the protocol launch:** retain the current launch and rendezvous.
   This does not meet the request to start the agent independently and depends
   on the handler that failed in the integrated browser.

## Proposed implementation details

- Use `PHOTOMASTER_PRINT_TOKEN` as the required environment variable. Document
  generating a random value with Python's `secrets.token_urlsafe(32)` and
  setting it in PowerShell before starting the agent. Do not print the token.
- Keep production as the default allowed origin. Add an explicit
  `serve --allow-dev-origin` option that allows only the exact existing
  development origin `http://127.0.0.1:4319`; do not accept arbitrary origins.
- Keep the API on an OS-assigned loopback port; print a copyable
  `http://127.0.0.1:<port>` URL. The UI accepts only that HTTP loopback form
  with an explicit valid port and no credentials, path, query, or fragment.
- Validate the configured token once at startup and keep only its SHA-256
  digest in the authorization store. Compare candidate digests with
  `hmac.compare_digest`; reject missing or invalid Bearer credentials with a
  clear 401 response and safe error code. Do not assign an expiry to this
  configured-token credential; stopping the process invalidates it.
- Reuse the existing exact-Origin CORS policy. All API routes, including
  health/status, require the configured token. Remove `/api/session/exchange`,
  launch-key/ticket stores, rendezvous listener, custom URI parsing/registration
  for launching, and their UI callback/polling behavior.
- Print Studio shows the URL and token fields while disconnected, a Connect
  action, and a concise stage-specific status/error. Save the URL/token to
  `sessionStorage` when the user connects; on reload, restore them and reconnect
  automatically. A Disconnect action clears the saved values.
- Keep an explicit `uninstall-protocol` cleanup command temporarily so users
  can remove a previous per-user Windows URI registration. Do not register,
  launch, or automatically alter the registry. Remove obsolete install/launch
  code and document the one-time cleanup.
- Update focused Python and web tests plus the Print Agent setup/connection
  documentation. Test authentication, token validation, allowed/disallowed
  origins, URL validation, connection without side effects, and failure
  messages. Then test the current integrated browser tab; report any browser
  permission blocker rather than claiming the direct connection works.

## Acceptance

- `serve` refuses to start without a sufficiently long token and starts on
  loopback when configured.
- The default origin is production; `--allow-dev-origin` enables only the
  configured local development origin.
- The terminal reports the API URL without disclosing the token.
- The UI connects with the matching URL/token and rejects a wrong token,
  malformed/non-loopback URL, or disallowed origin.
- Refreshing the same tab restores and reconnects with the saved URL/token;
  Disconnect clears them. The configured token remains valid while the agent
  process is running, including beyond six hours.
- No custom-protocol or rendezvous code is needed for the connection.
- No photo is opened and no print job is queued by connecting.
- Focused Python and web checks pass, and the integrated-browser result is
  recorded accurately.
