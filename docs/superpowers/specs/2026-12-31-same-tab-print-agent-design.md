# Same-Tab Print Agent Handoff Design

## Intent

Allow the Print Studio tab that launches the Windows Print Agent to receive its handoff and connect, rather than waiting for a callback in Windows' default browser.

## Goals

- Connect the originating browser tab without navigating it or opening another browser.
- Keep the Print Agent's main API on an OS-assigned ephemeral loopback port.
- Preserve one-use, short-lived bearer credentials and exact-origin checks.
- Keep all photo operations local; do not start a print job as part of connection.
- Report safe connection stage and error codes without exposing credentials.

## Non-goals

- Changing printer configuration, photo handling, or print-job behavior.
- Sending photos to a backend or any external service.
- Making the Windows default browser the connection target.

## Constraints

- The rendezvous listener binds only to `127.0.0.1:4318`.
- The existing Print API continues to bind to an OS-assigned loopback port.
- Only the exact production or opted-in development Origin is allowed.
- The launch key and handoff ticket are one-use and expire after 60 seconds.
- The API session remains a 30-minute Bearer token.
- No print operation occurs during the handoff.
- The target is the supplied VS Code browser tab; local-network permission denial is surfaced, never bypassed.
- Other processes running as the same Windows user are outside the threat model.

## Approaches

- **Fixed API port:** one listener is simpler, but changes the existing ephemeral API binding and can collide with another local service.
- **Fixed rendezvous plus ephemeral API (selected):** the tab polls a known local port for the ephemeral API port and one-use handoff ticket. This preserves the existing API binding, at the cost of a second listener and a fixed-port conflict case.
- **System-default-browser callback:** already implemented, but cannot deliver to the originating integrated-browser tab and therefore does not meet the goal.

## Approved design

The initiating tab generates a cryptographically random launch key and includes it in the strict `photomaster-print://` launch URI. The agent validates the key, starts its existing ephemeral API and a minimal rendezvous service on `127.0.0.1:4318`, and associates the launch key with a 60-second handoff ticket and API port. The rendezvous service accepts only a Bearer launch key from the exact allowed Origin and returns the associated `{port, ticket}` once. The browser polls this service with a bounded timeout, then uses the existing Bearer exchange and session API flow. The agent does not call `webbrowser.open`.

The rendezvous listener exposes only the handoff endpoint, rejects disallowed Origins and invalid/replayed/expired keys, and fails safely if its fixed port is unavailable. Tests cover security rules, service lifecycle, browser polling and timeout, and a real current-tab connection without printing.

## Threat model and browser behavior

The handoff protects against hostile web Origins and replay. Other software running as the same Windows user is out of scope; the user confirmed that boundary. The UI starts loopback polling from the explicit connection click. If the browser blocks that request or requires permission that is denied, the UI reports a recoverable error and does not attempt to bypass browser controls.
