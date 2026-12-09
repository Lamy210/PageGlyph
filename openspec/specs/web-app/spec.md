# Browser-like Web UI

## Purpose

Let a user open an arbitrary web page in PageGlyph, see translations applied in
place, and switch back to the original without installing the extension.

## Requirements

### Requirement: Browser shell

The server SHALL serve `/web` with a URL field, back/forward/reload, a
Translate control, an Original/Translated switch, Cancel, and a collapsible
settings panel. The toolbar SHALL stay minimal and the page SHALL use the
remaining viewport.

#### Scenario: open a page

- **WHEN** the user enters `https://example.com`
- **THEN** the page is loaded through the proxy inside the shell
- **AND** the URL bar and history reflect the address.

### Requirement: Reverse proxy

`GET /web/proxy` SHALL fetch HTML with an SSRF guard, reject non-HTML
responses, cap size and redirects, strip frame-blocking headers and the
original `<base>`/meta CSP, inject `<base href="final-url">` and the bridge
script. Private/loopback addresses SHALL be rejected unless
`web.allow_private_fetch` is enabled.

#### Scenario: private address

- **WHEN** a user submits `http://127.0.0.1/`
- **THEN** the proxy returns 403 by default.

#### Scenario: framing was blocked

- **WHEN** the origin sends `X-Frame-Options: DENY`
- **THEN** the proxy response does not forward it
- **AND** the page still loads in the shell.

### Requirement: Isolation

The proxied document SHALL be sandboxed without same-origin access, using both
the iframe `sandbox` attribute and a CSP `sandbox` directive. The bridge SHALL
communicate with the shell by nonce-validated `postMessage` only.

#### Scenario: hostile script

- **WHEN** the proxied page runs a script that reads `document.cookie`
- **THEN** it cannot read PageGlyph cookies or storage.

### Requirement: In-place translation

The bridge SHALL translate text nodes, images, CSS backgrounds, canvas and SVG
in place, support replace and bilingual modes, restore the exact original on
request, cancel between batches, and observe added DOM for optional dynamic
translation.

#### Scenario: switch back

- **WHEN** the user chooses Original
- **THEN** every changed node, image, canvas and style is restored.

#### Scenario: dynamic content

- **WHEN** the page adds new text after translation
- **THEN** it is translated when dynamic translation is enabled.

### Requirement: Navigation

Link clicks inside the proxied page SHALL be routed to the shell so navigation
continues through the proxy. Same-document `pushState`/`popstate` SHALL update
the URL bar without leaving the shell.

### Requirement: Optional WebLLM

The shell MAY translate text with an in-browser WebLLM model when the model
bundle is installed and the user consents to the first-use download. OCR for
images SHALL use the local server. Failure SHALL fall back to the server.

#### Scenario: WebGPU missing

- **WHEN** WebLLM cannot start
- **THEN** text translation is retried through the local server.


### Requirement: Browser OCR lab

The server SHALL serve `/web/lab`, an opt-in PoC that runs PaddleOCR.js in the
browser with locally served models, compares its output and timing with the
server OCR endpoint, translates recognized text, and renders it onto a canvas.
It SHALL detect WASM, SIMD, threads, WebGPU and `shader-f16`, select a backend
adaptively, and fall back to the server when browser OCR is unavailable.

#### Scenario: WebGPU unavailable

- **WHEN** the browser has no WebGPU adapter
- **THEN** the lab uses WASM SIMD
- **AND** the UI reports the detected capabilities.

#### Scenario: no browser backend

- **WHEN** neither WebGPU nor WASM is usable
- **THEN** the lab reports that server OCR should be used.

#### Scenario: privacy

- **WHEN** browser OCR runs
- **THEN** the image stays in the browser
- **AND** only recognized text is sent to the server for translation.


### Requirement: MangaDex chapter reader

The web UI SHALL detect MangaDex chapter URLs and open a native reader backed by
the public MangaDex API instead of the reverse proxy. It SHALL show chapter
metadata and page count, serve original and translated pages through the local
server, translate pages lazily as they approach the viewport, show per-page
status, support per-page and global original/translated switching, cancel and
re-translate. It SHALL NOT store chapter URLs or page content in the repository.

#### Scenario: chapter URL

- **WHEN** the user enters `https://mangadex.org/chapter/<uuid>`
- **THEN** the reader loads the chapter and lists its pages.

#### Scenario: translate visible

- **WHEN** the user chooses Translate visible
- **THEN** pages near the viewport are OCR-translated and replaced
- **AND** each page can be switched back to the original.

#### Scenario: cancel

- **WHEN** the user cancels
- **THEN** queued pages stop and in-flight requests are aborted.
- **AND** the server sets a cooperative cancel event so the pipeline stops before
  rendering or caching the page.

#### Scenario: title page

- **WHEN** the user enters `https://mangadex.org/title/<uuid>`
- **THEN** a chapter list with a language selector is shown
- **AND** selecting a chapter opens the reader
- **AND** the chapter reader can return to the list.
