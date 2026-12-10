# pgv2-security-boundaries — local API provenance and SSRF hardening

## Why

The server treats a loopback peer as fully trusted. With the default
`server.cors_origins = ["*"]`, a page on any website can call
`http://127.0.0.1:51042/api/v1/config`, read local configuration, call
`/api/v1/cache/clear`, or submit translation work from the user's browser. A
DNS-rebinding page reaches the same endpoints with a loopback peer address.

`validate_public_url` resolves DNS, then the HTTP client resolves again when it
connects. The source comment acknowledges the remaining rebinding window.

## What changes

- Split authentication into two scopes: an ImageTrans/OpenAI compatibility scope
  that covers translation, OCR and model listing, and an administration scope
  that covers configuration, status, cache and diagnostics.
- Administration requires a trusted `Host` and a non-cross-origin request.
  Loopback hostnames (`127.0.0.1`, `localhost`, `[::1]`), `server.host` and
  `server.allowed_hosts` pass; cross-origin and `null` origins are rejected with
  403. Local processes are outside this browser boundary.
- A public server requires the token for every request, including
  loopback-looking requests through a same-host reverse proxy.
- Keep CORS permissive for compatibility endpoints so ImageTrans and extension
  origins keep working; administration is protected by the provenance check
  instead of by changing CORS. A public deployment can still narrow origins.
- Validate the peer address actually connected to, using the httpx network
  stream, before reading a response body. This closes the DNS-rebinding window
  left by pre-connect resolution. Keep redirect re-validation, size caps and
  timeouts.
- Never treat page-fetch permission as permission to send content to an
  external inference provider.

## Non-goals

- Accounts, passwords, or a hosted control plane.
- Changing the ImageTrans wire format.
- TLS interception or disabling certificate verification.

## Impact

Administration calls from a browser must be same-origin (or from a configured
origin) and, on a public server, carry the token. Existing ImageTrans and
extension clients keep working because they use the compatibility scope. Users
who intentionally expose the server set `api_token`; `allowed_hosts` can narrow
the Host check further.

## Acceptance

- [x] Cross-origin `GET /api/v1/config` without a token is rejected.
- [x] Cross-origin `POST /api/v1/cache/clear` without a token is rejected.
- [x] A loopback request with an untrusted `Origin` cannot reach administration.
- [x] A rebound `Host` cannot reach administration.
- [x] ImageTrans `/translate` and `/v1/translate` still work on loopback, and an
      extension origin is accepted on compatibility endpoints.
- [x] A public server requires the token even when the peer looks loopback.
- [x] An outbound fetch whose connected peer is private is refused before the
      body is read.
- [x] Tests cover each boundary with no real network access.
