# Security Policy

## Supported versions

PageGlyph is pre-1.0. Security fixes are applied to `main` and the latest
release.

## Reporting a vulnerability

Please use GitHub's **private vulnerability reporting** on
`Lamy210/PageGlyph` (Security → Advisories → Report a vulnerability). Do not
open a public issue for an unfixed vulnerability.

Include:

- affected version/commit,
- reproduction steps,
- impact (data exposure, RCE, SSRF, auth bypass, etc.),
- any suggested fix.

We aim to acknowledge within 72 hours and to publish an advisory after a fix is
available.

## Threat model

PageGlyph is a local service that processes untrusted images and PDFs.

| Risk | Mitigation |
|---|---|
| Malicious image/PDF exploit | Pillow/PDFium limits, 60 MP cap, 40 MB upload cap, no shell execution on input |
| Decompression bombs | `Image.MAX_IMAGE_PIXELS`, explicit pixel check |
| SSRF | Translation inputs never trigger server-side fetches. The optional `/api/v1/fetch-image` helper is HTTP(S)-only, re-validates every redirect, rejects loopback/private/link-local/reserved addresses (DNS-resolved) unless `server.allow_private_image_fetch` is explicitly enabled, validates the connected peer before reading the body, and caps content type, size and redirect count |
| Path disclosure | File-path `src` is intended for local clients; public mode requires a token |
| LAN exposure | Loopback bind by default; public bind requires an API token, and a public server always requires it even through a loopback reverse proxy |
| Browser-based administration / DNS rebinding | `/api/v1/config`, `/status`, `/cache/*` and `/diagnostics/*` require a trusted `Host` and reject cross-origin (including `null`) origins. Local processes are outside this browser boundary |
| Prompt/model abuse | Requests are translation-scoped; no tool execution by models |
| Secret leakage | Keys from env/config only, redacted in config/CLI, never logged |
| Cache privacy | Local SQLite only; `cache.enabled=false` and delete support |
| Supply chain | Pinned ranges, CI tests, licence allow-list, no remote extension code |

## Public deployments

If you set `server.public=true`:

1. Set a strong `server.api_token`. It is required for every API request, even
   when the connection looks loopback-local through a reverse proxy.
2. Put the service behind a reverse proxy with TLS.
3. Restrict access by network/firewall.
4. Set `server.allowed_hosts` to the hostnames clients use if you need to
   narrow the Host header further.
5. Disable file-path inputs at the proxy or run in a container with no host
   mounts.
6. Monitor disk usage; the cache stores translated text and rendered images.

Do not expose an unauthenticated instance to the internet.
