# P2 Tasks

## Status Note (2026-12-12)

WXT + TypeScript scaffold created. Legacy JS entrypoints preserved via `public/`
directory so the extension remains fully functional during incremental migration.
TS modules in `src/lib/` (shared.ts, storage.ts, health.ts, messaging.ts) are
compiled and typecheck-clean but not yet wired into runtime execution.
All translation logic currently runs through the original JS files.
Migration strategy: Option A (preserve old JS, migrate incrementally).

## Foundation

- [~] TypeScript + WXT/Vite project, shared code Chrome/Firefox (scaffold done, legacy JS active, TS not yet wired)
- [ ] Settings storage, token handling, server health probe (TS modules written, not connected to runtime)
- [ ] Messaging: content script ↔ background; typed API client (TS protocol defined, legacy chrome.runtime.onMessage still active)
- [x] Playwright + web-ext test harness

## Page text

- [x] TreeWalker block segmentation, inline nodes, skip code/pre/script
- [x] Batch translate with paragraph context
- [x] Inline replacement + bilingual mode + overlay mode
- [x] WeakMap originals, exact revert
- [x] MutationObserver with own-mutation suppression
- [x] Shadow DOM + iframe support
- [x] Language detection and skip rules

## Media

- [ ] `<img>`/`srcset`/`<picture>` translation with hash cache
- [ ] CSS background images
- [ ] Canvas snapshot → translate → overlay, ResizeObserver alignment
- [ ] SVG `<text>`/`<tspan>` translation
- [ ] Tainted canvas handling and user notice

## PDF

- [ ] Bundle pdf.js viewer (Apache-2.0)
- [ ] Upload PDF to server, display translated PDF stream
- [ ] Overlay original/translated toggle
- [ ] Firefox action and Chrome mimeHandler path

## UX / release

- [ ] Popup: translate page, revert, language select, image/canvas toggles
- [ ] Options: server URL, token, auto-translate domains, shortcuts
- [ ] Accessibility, RTL, vertical CJK styling
- [ ] Chrome Web Store / Firefox AMO packages, privacy policy
- [ ] Store screenshots and demo video
