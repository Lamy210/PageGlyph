# Browser Extension

## Purpose

Translate page text, images, canvas and SVG in Chrome/Edge and Firefox while
keeping all content local and allowing a clean revert.

## Requirements

### Requirement: One codebase, two browsers

The extension SHALL use Manifest V3 semantics for Chrome/Edge and load in
Firefox 128+ with no Chrome-only APIs on the critical path.

#### Scenario: Firefox install

- **WHEN** the packaged Firefox build is loaded temporarily
- **THEN** page translation and options work
- **AND** no service-worker-only API is required.

### Requirement: Page text translation

The extension SHALL walk visible block-level text nodes, batch them to the local
server, insert translations without destroying event handlers, and support
reverting to the original.

#### Scenario: dynamic page

- **WHEN** new content is appended after translation starts
- **THEN** a debounced MutationObserver translates it once
- **AND** the extension's own insertions do not retrigger the observer.

#### Scenario: revert

- **WHEN** the user disables translation on a site
- **THEN** every changed text node and attribute is restored exactly.

### Requirement: Image translation

The extension SHALL translate `<img>`, `<picture>`, CSS background images and
lazy-loaded images by sending bytes to `/api/v1/translate/image` and swapping in
the result, with an image-hash cache.

#### Scenario: srcset

- **WHEN** a responsive image is translated
- **THEN** the displayed source is replaced and the original is stored for revert.

### Requirement: Canvas and SVG

The extension SHALL snapshot `<canvas>` content, translate it, and draw it back
as an overlay so the original drawing is preserved and can be hidden. SVG
`<text>`/`<tspan>` content SHALL be translated through the text API and replaced
in place.

#### Scenario: tainted canvas

- **WHEN** a canvas cannot be read due to cross-origin content
- **THEN** the extension reports a non-fatal notice and leaves the canvas intact.

### Requirement: Overlay display

Translated DOM text SHALL be inserted inline or as an overlay with original
text available on hover/focus. Image/canvas overlays SHALL be positioned with a
ResizeObserver and removed cleanly.

#### Scenario: scrolling

- **WHEN** a translated canvas overlay scrolls with the page
- **THEN** it stays aligned with the canvas bounds.

### Requirement: Local-only networking

The extension SHALL call only the configured PageGlyph origin (default
`http://127.0.0.1:51042`), SHALL NOT load remote code, and SHALL NOT use cloud
translation by default.

#### Scenario: server offline

- **WHEN** the local server is unreachable
- **THEN** the extension shows a clear error and does not fall back to a cloud
  service silently.

### Requirement: Per-site controls

The options page SHALL provide server URL, source/target language, text/image/
canvas toggles, auto-translate domains, and a pairing token for non-loopback
servers.

#### Scenario: token

- **WHEN** a token is configured
- **THEN** every API request carries it
- **AND** the token is stored in extension storage, never in page context.


### Requirement: Optional in-browser inference

The extension MAY translate in the browser using WebLLM (WebGPU) or an optional
Transformers.js/WASM bundle. Browser inference SHALL be opt-in, SHALL require an
explicit consent flag before downloading model weights, SHALL keep source text
in the browser, and SHALL fall back to the local server when loading or
inference fails.

#### Scenario: consent not granted

- **WHEN** a browser backend is selected but model-download consent is off
- **THEN** translation uses the local server
- **AND** no model host request is made.

#### Scenario: WebGPU unavailable

- **WHEN** WebLLM cannot start because WebGPU is missing
- **THEN** the extension reports the error
- **AND** retries the translation through the local server.
