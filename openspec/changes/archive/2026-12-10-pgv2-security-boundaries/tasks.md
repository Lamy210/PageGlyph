# pgv2-security-boundaries — tasks

## Authentication scopes

- [x] Define `compat` and `admin` scopes in `deps.py`.
- [x] Apply the compatibility scope to `/translate`, `/translateRegion`,
  `/v1/*`, `/api/v1/translate/*`, `/api/v1/ocr` and `/api/v1/fetch-image`.
- [x] Apply the admin scope to `/api/v1/config`, `/api/v1/status`,
  `/api/v1/cache/*` and `/api/v1/diagnostics/*`.
- [x] Require the token for every request on a public server, including
  loopback-looking proxy requests. Local loopback administration stays available
  when the server is not public so the workbench keeps working.

## Request provenance

- [x] Reject admin requests with an untrusted `Host`.
- [x] Reject cross-origin and `null` origins for administration.
- [x] Allow loopback names, `server.host`, `server.allowed_hosts`, loopback
  origins and configured origins.
- [x] Keep CORS permissive for compatibility endpoints and document that
  administration is protected by provenance checks instead.
- [x] Add tests for allowed and rejected hosts/origins.

## Outbound fetch

- [x] Chosen strategy: inspect the connected peer from the httpx network stream
  before reading the response body.
- [x] Apply the check to the web proxy and the image fetcher.
- [x] Cover redirect targets (each response is checked before following).
- [x] Keep size, redirect-count and timeout limits.
- [x] Add unit tests for private IPv4/IPv6, public peers, opt-in and missing
  transport info.
- [x] Document the residual case: a transport that reports no peer falls back to
  the pre-connect check.

## Verification

- [x] ImageTrans and extension contract tests still pass.
- [x] `SECURITY.md` documents the trust boundary, token rule and Host allow-list.
- [x] Run pytest, ruff, format, licence check.
