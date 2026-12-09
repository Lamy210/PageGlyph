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
- Loopback alone must not authorise administration. When a token is configured,
  administration always requires it; when no token is configured, administration
  requires a same-origin local request and rejects cross-origin browser calls.
- Validate `Origin` and `Host` on state-changing requests. Same-origin, loopback
  hostnames (`127.0.0.1`, `localhost`, `[::1]`) and configured origins pass;
  everything else is rejected with 403.
- Replace the default `cors_origins = ["*"]` with an explicit local set while
  keeping ImageTrans compatibility. Document how to widen it.
- Add connect-time peer validation for outbound fetches so the address that is
  actually connected to is re-checked. Keep redirect re-validation, size caps
  and timeouts.
- Never treat page-fetch permission as permission to send content to an
  external inference provider.

## Non-goals

- Accounts, passwords, or a hosted control plane.
- Changing the ImageTrans wire format.
- TLS interception or disabling certificate verification.

## Impact

Administration calls from a browser need a token unless they are same-origin.
Existing ImageTrans and extension clients keep working because they use the
compatibility scope. Users who intentionally expose the server must set
`api_token` and explicit CORS origins.

## Acceptance

- [ ] Cross-origin `GET /api/v1/config` without a token is rejected.
- [ ] Cross-origin `POST /api/v1/cache/clear` without a token is rejected.
- [ ] A loopback request with an untrusted `Origin` cannot reach administration.
- [ ] ImageTrans `/translate` and `/v1/translate` still work on loopback.
- [ ] An outbound fetch that resolves to a private address after validation is
      refused, including through a redirect.
- [ ] Tests cover each boundary with no real network access.
