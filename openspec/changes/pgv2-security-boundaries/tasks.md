# pgv2-security-boundaries — tasks

## Authentication scopes

- [ ] Define `compat` and `admin` scopes in `deps.py`.
- [ ] Apply the compatibility scope to `/translate`, `/translateRegion`,
  `/v1/*`, `/api/v1/translate/*`, `/api/v1/ocr`.
- [ ] Apply the admin scope to `/api/v1/config`, `/api/v1/status`,
  `/api/v1/cache/*`, `/api/v1/diagnostics/*`.
- [ ] Require the token for admin even from loopback when a token is set.

## Request provenance

- [ ] Reject cross-origin state-changing requests via `Origin`/`Host` checks.
- [ ] Allow `127.0.0.1`, `localhost`, `[::1]` and configured origins.
- [ ] Change the default CORS origin set from `*` to explicit local origins.
- [ ] Add tests for allowed and rejected origins.

## Outbound fetch

- [ ] Decide and document the connect-time strategy (pinned validated IP with a
  Host header, or a custom transport that inspects the peer).
- [ ] Re-validate the connected peer address, not only the pre-connect DNS
  answer.
- [ ] Cover redirect targets with the same check.
- [ ] Keep size, redirect-count and timeout limits.
- [ ] Add tests using a local fake resolver/transport.
- [ ] If full pinning is not feasible, record the residual rebinding window in
  `SECURITY.md` instead of claiming it is closed.

## Verification

- [ ] ImageTrans and extension contract tests still pass.
- [ ] `SECURITY.md` documents the trust boundary and token setup.
- [ ] Run pytest, ruff, format, licence check.
