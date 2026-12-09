# Browser-like web UI (`/web`)

PageGlyph can open a web page in a minimal browser shell and apply translation
in place — no extension required. It is inspired by Google Translate Websites
but keeps all processing local.

Open `http://127.0.0.1:51042/web` after starting the server.

## What you get

- URL bar, back, forward, reload and Go.
- A content-first layout: one 50 px toolbar and the page below.
- Translate / Original / Cancel, with reprocessing.
- Replace or bilingual display.
- Optional dynamic-content translation.
- A collapsible settings panel (languages, targets, engine, token).
- Optional in-browser WebLLM translation (WebGPU); OCR stays on the server.

## How it works

```
┌──────────── shell (/web) ────────────┐
│ toolbar + settings + API calls       │
│ ┌──── sandboxed iframe ────────────┐ │
│ │ proxied HTML + <base> + bridge   │ │
│ │  postMessage ↑↓ translation      │ │
│ └──────────────────────────────────┘ │
└──────────────────────────────────────┘
        │ /web/proxy            │ /api/v1/*
        ▼                       ▼
   SSRF-guarded fetch      local pipeline
```

- `/web/proxy` fetches the HTML, strips the original `<base>` and meta CSP,
  injects `<base href="final-url">` so images/CSS/scripts keep loading from the
  origin, and injects the bridge.
- The iframe is sandboxed **without** `allow-same-origin`; the response also
  carries a CSP `sandbox` directive. Third-party scripts cannot read PageGlyph
  cookies, storage or the API.
- The bridge sends text/image requests to the shell with `postMessage`; the
  shell calls the local API and returns the result. Link clicks are routed back
  to the shell so navigation stays proxied.
- `pushState`/`popstate` update the URL bar without leaving the shell.

## Why not a plain iframe?

Many sites send `X-Frame-Options` or CSP `frame-ancestors` and refuse to be
framed. Even when framed, a cross-origin iframe cannot be inspected or
translated. A reverse proxy makes the document same-origin for the bridge while
the sandbox removes same-origin privileges from the page's own scripts.

## Configuration

```toml
[web]
enabled = true
allow_private_fetch = false   # allow localhost/private test pages
max_html_mb = 8
timeout_s = 30
max_redirects = 5
```

`allow_private_fetch` is off by default (SSRF protection). Enable it only for
trusted local pages. Image URLs fetched for OCR use the separate
`server.allow_private_image_fetch` switch.

## WebLLM

If a WebLLM bundle is available, the settings panel offers **Browser WebLLM
(WebGPU)**. The server looks for it in:

1. `server/src/pageglyph/web/vendor/webllm.js`
2. `extension/dist/chrome/vendor/webllm.js` (after `cd extension && npm run build`)
3. `$PAGEGLYPH_HOME/models/webllm/webllm.js`

The bundle is never committed. Model weights are downloaded by the browser only
after the consent checkbox is enabled. If WebGPU or the model is unavailable,
text translation falls back to the local server. OCR for images always uses the
server (RapidOCR / Apple Vision).

## Security model

- SSRF guard on every redirect; private addresses blocked by default.
- HTML only; size, timeout and redirect caps.
- Sandbox without same-origin; nonce-validated `postMessage`.
- The proxy response carries `Cache-Control: no-store` and `Referrer-Policy:
  no-referrer`.
- API token: the shell sets an HttpOnly `pageglyph_web` cookie via
  `POST /web/session` before loading a page or chapter, so iframe images and
  proxy requests work without putting the token in the iframe URL.
- Legacy encodings: the proxy prefers the page's `<meta charset>` (for example
  Shift-JIS) before the HTTP header, then UTF-8.
- No telemetry and no external API calls for translation by default.

## Limitations

- Sites that depend on cookies, localStorage, service workers, or same-origin
  `fetch`/XHR may not work fully; the document runs in an opaque origin.
- Forms submit to the original site, outside the proxy.
- Canvas is translated only when it is not tainted; otherwise it is skipped.
- WebLLM quality/speed is below the server's Gemma 4 E4B path; 1.5B is the
  default, 0.5B is a smoke-test model.
- A headless-browser mode for authenticated/JS-heavy sites is future work.

## Verification

Local end-to-end (Playwright, 2026-12-08) against a local test site:

- Translated `こんにちは世界` → "Hello world".
- Original restored the Japanese exactly.
- Re-translation worked after revert.
- Dynamically added text was translated.
- The page image was OCR-translated and replaced.
- Link navigation stayed in the shell and the second page translated.
- WebLLM mode (`Qwen2.5-0.5B`, WebGPU) translated `こんにちは世界` →
  "Hello, World".

Run the checks:

```bash
# Python unit tests (proxy, CSP, SSRF, shell)
pytest server/tests/test_web.py -q

# Web UI E2E (needs a server with private fetch enabled)
PAGEGLYPH_WEB__ALLOW_PRIVATE_FETCH=true \
PAGEGLYPH_SERVER__ALLOW_PRIVATE_IMAGE_FETCH=true \
pageglyph serve --port 51044
cd extension && PAGEGLYPH_URL=http://127.0.0.1:51044 node tests/web-ui-e2e.mjs

# Optional WebLLM check (downloads ~250 MB, needs WebGPU)
PAGEGLYPH_WEBLLM_E2E=1 PAGEGLYPH_URL=http://127.0.0.1:51044 \
  node tests/web-ui-webllm-e2e.mjs
```
