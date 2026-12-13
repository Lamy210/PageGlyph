# PageGlyph Store Assets Specification

**Last updated:** 2026-12-13

This document specifies the screenshots and demo video required for Chrome Web Store and Firefox AMO listings. All assets should be generated from a clean install of the extension with the local PageGlyph server running.

## Screenshots

### Chrome Web Store (1280×800 or 640×400)

| # | Filename | Description |
|---|----------|-------------|
| 1 | `chrome-popup-translate.png` | Popup open on a Japanese news site, showing "Translate page" button and language selectors (ja→en). Status reads "Started. Watch the page." |
| 2 | `chrome-translated-page.png` | Same news site after translation, with English text replacing Japanese. Bilingual mode toggle visible in popup. |
| 3 | `chrome-image-translation.png` | A manga/comic page with translated speech bubbles. Context menu showing "Translate image" option highlighted. |
| 4 | `chrome-pdf-viewer.png` | PDF viewer tab showing a scanned Japanese document with translated overlay. Original/Translated toggle visible in header. |
| 5 | `chrome-options-server.png` | Options page → Local server section. Server URL field populated, "Test connection" showing green "Connected: translation + ocr". |

### Firefox AMO (1280×800 recommended)

Same five compositions as Chrome, but captured in Firefox with:
- Firefox-native UI chrome (address bar, toolbar)
- `browser.action` icon visible in toolbar
- No MV3 service worker indicators

Filenames: `firefox-popup-translate.png`, `firefox-translated-page.png`, `firefox-image-translation.png`, `firefox-pdf-viewer.png`, `firefox-options-server.png`.

## Demo Video (30–60 seconds, MP4/WebM)

### Script

1. **0:00–0:05** — Open a Japanese webpage. Click the PageGlyph toolbar icon. Popup appears.
2. **0:05–0:10** — Select source: Japanese, target: English. Click "Translate page."
3. **0:10–0:20** — Watch the page translate in real time. Scroll to show paragraph-by-paragraph replacement.
4. **0:20–0:28** — Right-click an embedded image → "Translate image." Translated overlay appears.
5. **0:28–0:38** — Open PDF viewer via context menu on a PDF link. Upload a scanned document. Toggle between original and translated views.
6. **0:38–0:45** — Open Options page. Show server connection test. Toggle bilingual mode.
7. **0:45–0:50** — Revert the page. Close popup. End card: "PageGlyph — local-first translation."

### Technical Requirements

- Resolution: 1920×1080 or 1280×720
- Frame rate: 30fps minimum
- Format: MP4 (H.264) for Chrome Web Store; WebM (VP9) preferred for Firefox AMO
- No audio required (visual-only demo)
- Subtitles/captions optional but recommended for accessibility
- File size: <100MB

## Icons

Store listing icons are already provided in `extension/icons/`:
- `icon16.png` (16×16)
- `icon32.png` (32×32)
- `icon48.png` (48×48)
- `icon128.png` (128×128)

Chrome Web Store also needs a **512×512** promotional icon and a **1400×560** marquee banner. These are not yet generated.

## Generation Notes

- Use a consistent browser theme (light or dark) across all screenshots
- Ensure the PageGlyph server status shows "online" or version info (not "checking…")
- Blur or redact any personal/sensitive content in example pages
- Use public-domain or CC-licensed example content (e.g., Wikipedia JA, Project Gutenberg PDFs)
- For automated capture: Playwright headed mode with `--headed` flag, or manual capture with OS screenshot tools
