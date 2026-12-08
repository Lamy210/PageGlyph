# ADR 0009 — Browser-like web page translation UI

- Status: Accepted
- Date: 2026-12-08

## Context

Users want a Google Translate Websites-like experience: paste a URL, read the
page in a browser-like shell, and see translations applied in place, without
installing the extension. The page must keep its layout, images, links and
scrolling, and support original/translated switching, reprocessing, cancel and
dynamic content.

## Options considered

| Approach | Layout/assets | DOM access | Works when framing is blocked | Auth/cookies | Cost |
|---|---|---|---|---|---|
| Plain `<iframe>` | native | no (cross-origin) | **no** (`X-Frame-Options`, CSP `frame-ancestors`) | browser | lowest |
| Reverse proxy + `<base>` + bridge | native | yes (same-origin HTML) | yes | no cookies by default | medium |
| Browser extension | native | yes | yes | browser | install required |
| Headless browser (CDP) | native | yes | yes | ephemeral profile | high (Chromium per session) |

A plain iframe is not viable for arbitrary sites. A full asset-rewriting proxy is
large and fragile. A headless browser is the most compatible for JS-heavy and
authenticated sites but costs hundreds of MB of RAM per session and needs a
strong isolation story.

## Decision

Use a **reverse proxy with a `<base>` element and a sandboxed iframe**:

- `GET /web/proxy?url=…` fetches HTML with an SSRF guard, strips the original
  `<base>` and meta CSP, injects `<base href="final-url">` so relative assets
  load directly from the origin, and injects a bridge script.
- The page is served with `Content-Security-Policy: sandbox allow-scripts
  allow-forms allow-popups allow-modals; frame-ancestors 'self'` and the iframe
  also uses `sandbox` without `allow-same-origin`. Third-party scripts therefore
  run in an opaque origin and cannot read PageGlyph storage, cookies or the API.
- The bridge talks to the shell with `postMessage` (nonce-validated). The shell
  performs translation and image fetching through the local API. Link clicks
  are routed through the shell so navigation stays proxied.
- The shell provides browser chrome (back/forward/reload/URL), a minimal
  toolbar, original/translated switching, cancel, reprocessing, a collapsible
  settings panel, and a status line.
- Translation can use the local server or optional in-browser WebLLM (WebGPU).
  OCR for images remains server-side; browser OCR is future work.
- The extension remains the best choice for authenticated, cookie-heavy or
  service-worker sites. This UI is an additional, install-free path.

## Consequences

- Static and server-rendered pages work well with no asset rewriting.
- Pages that rely on same-origin `fetch`/XHR, cookies, localStorage, service
  workers or CSP-dependent scripts may degrade. Forms submit outside the proxy.
- The page cannot read the shell URL; SPA routes are reported through
  `pushState`/`popstate` and reflected in the URL bar.
- Private/loopback fetching is off by default; enable
  `web.allow_private_fetch` only for trusted local test pages.
- A headless-browser mode remains a future option for sites that need a real
  browser profile.
