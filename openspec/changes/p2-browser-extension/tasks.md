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

- [x] `<img>`/`srcset`/`<picture>` translation with hash cache
- [x] CSS background images
- [x] Canvas snapshot → translate → overlay, ResizeObserver alignment
- [x] SVG `<text>`/`<tspan>` translation
- [x] Tainted canvas handling and user notice

## PDF

- [x] Bundle pdf.js viewer (Apache-2.0)
- [x] Upload PDF to server, display translated PDF stream
- [x] Overlay original/translated toggle
- [x] Firefox action and Chrome PDF entry path (deviation: Chrome MV3 lacks stable mimeHandler API; implemented via context menu + action.onClicked instead of declarativeNetRequest redirect)

## UX / release

- [x] Popup: translate page, revert, language select, image/canvas toggles
- [x] Options: server URL, token, auto-translate domains, shortcuts
- [x] Accessibility, RTL, vertical CJK styling
- [x] Chrome Web Store / Firefox AMO packages, privacy policy
- [ ] Store screenshots and demo video (specification document created in stores/ASSETS.md; actual assets not yet generated)


## Added from competitor-analysis-parity proposal
- [ ] Immersive Translate: SPA handling, shadow DOM, browser compat analysis
- [ ] FluentRead / TWP: real-time page translation architecture review
- [ ] Chrome/Firefox native translation API comparison
- [ ] Browser-native inference (WebLLM/Transformers.js) feasibility assessment
