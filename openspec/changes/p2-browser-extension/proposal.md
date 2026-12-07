# P2 — Browser extension for whole-page translation

## Why

The server is useful on its own, but the core promise is translating what the
user is looking at: page text, images, canvas and SVG, in place, privately.

## What changes

- Manifest V3 extension (Chrome/Edge) that also loads in Firefox 128+.
- Reversible DOM text translation with bilingual/overlay modes.
- Image, canvas and SVG translation via the local server.
- Per-site settings, auto-translate list, pairing token.
- pdf.js-based PDF viewer (bundled Apache-2.0) for scanned PDFs.

## Acceptance

- [ ] Translate a Japanese news page and a manga reader page; revert cleanly.
- [ ] Images and canvas overlays stay aligned on scroll/resize.
- [ ] Works with no cloud calls; server-only network.
- [ ] No duplicate translations from MutationObserver.
- [ ] Chrome + Firefox CI builds and Playwright smoke tests.
- [ ] Store-ready packages and privacy statement.
