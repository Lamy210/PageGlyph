# PageGlyph Browser Extension — Design Research
Date: 2026-12-08 · Status: research / pre-implementation · Target license: Apache-2.0
Scope: a local-first extension translating page text, images, Canvas/SVG and PDFs via a user-run PageGlyph server on loopback. This document recommends an architecture and API; it is not code.
## 0. TL;DR
- **MV3 only, one codebase**, Chrome/Edge + Firefox; no MV2.
- **TypeScript + WXT + Vite**; vanilla TS UI in Shadow DOM (no React in content scripts).
- Content script does **DOM discovery/rendering only**; all network I/O goes through the service
  worker or extension pages, never the page origin.
- Default UI is **bilingual insertion** (original untouched). "Replace" mutates text nodes only.
  Every change is recorded for lossless revert.
- Images: **src/srcset swap** for `<img>`, inline-style swap for CSS backgrounds, overlay only for
  canvas. Cache by **SHA-256 of bytes** in IndexedDB + server.
- PDF: **bundled pdf.js viewer**; `chrome.mimeHandler` on Chrome 151+, Firefox blocking
  `webRequest`, explicit "Open PDF in PageGlyph" fallback. Never script built-in viewers.
- Local API: versioned JSON over loopback, bearer token, batch-first, optional SSE via an
  **offscreen document**; core UX never depends on streaming.
## 1. Platform architecture
| Concern | Chrome / Edge (MV3) | Firefox (MV3) |
|---|---|---|
| Background | Service worker, no DOM, 30 s idle | Event page (`background.scripts`), DOM |
| One manifest | `service_worker` + `scripts`; Chrome ignores `scripts` (121+) | ignores `service_worker`, runs `scripts` (121+) |
| Blocking webRequest | Removed | Still supported |
| Host permissions | Install-time grant (broad warning) | Opt-in per site in UI |
| PDF interception | `mimeHandler` 151+ or URL redirect | Blocking `webRequest` redirect |
| Store extras | — | Gecko ID + `data_collection_permissions` |
Sources: [Chrome SW lifecycle](https://developer.chrome.com/docs/extensions/develop/concepts/service-workers/lifecycle),
[MDN background](https://developer.mozilla.org/en-US/docs/Mozilla/Add-ons/WebExtensions/manifest.json/background),
[Firefox MV3 migration](https://extensionworkshop.com/documentation/develop/manifest-v3-migration-guide/).

MV2 is gone from Chrome and legacy on AMO; maintaining it doubles the surface. Use one manifest with
both background keys and a tiny shim (`globalThis.browser ?? globalThis.chrome`), not a polyfill.
### 1.1 Process model
```
 Page (isolated world)              Extension SW / event page          Local server
 ┌────────────────────┐   msg     ┌────────────────────────┐  fetch   ┌───────────────┐
 │ scanner + renderer │──────────▶│ router, batching, cache│─────────▶│127.0.0.1:8787 │
 │ TreeWalker, observer│◀──────────│ auth, retry, image hash│◀─────────│ /v1/*, SQLite │
 │ Shadow-DOM UI      │           │ no DOM assumptions     │          │ token, cache  │
 └────────────────────┘           └────────────────────────┘          └───────────────┘
      ▲ all_frames:true, match_about_blank, match_origin_as_fallback
      │ open shadow roots traversed; closed roots unreachable by design
```
Since Chrome 85, content-script `fetch` is subject to the **page's** CORS/origin
([Chromium note](https://www.chromium.org/Home/chromium-security/extension-content-script-fetches)).
Firefox historically allowed host-permission fetches from content scripts, but don't rely on the
divergence. The worker/extension page with host permission is CORS-exempt and the only safe place
for an `Authorization` header.
**Local Network Access (LNA):** Chrome 142+ gates public-page → loopback behind a permission;
Chrome 145 split `local-network`/`loopback-network`; Chrome 156 removed the enterprise opt-out
([blog](https://developer.chrome.com/blog/local-network-access),
[chromestatus](https://chromestatus.com/feature/5152728072060928)). Google's guidance: extension
contexts with host permissions are allowed; **content scripts are the trap** because they request
as the page. Grant `http://127.0.0.1/*` (match patterns ignore ports) and call from the worker.
Firefox/Safari lack LNA (2026), so token auth still matters.
**Service worker rules:** terminated after 30 s idle (events/API calls reset); a single event/API
call >5 min or a `fetch()` response >30 s is killed; globals are lost, so persist state in
`storage.session`/IndexedDB; use `chrome.alarms`, not `setTimeout`. SSE is unsafe in the worker:
keep text batches short (25 s timeout) or stream from an **offscreen document** (Chrome) or the
Firefox event page, relayed via a Port.
([lifecycle](https://developer.chrome.com/docs/extensions/develop/concepts/service-workers/lifecycle),
[Chrome 110 change](https://developer.chrome.com/blog/longer-esw-lifetimes))
### 1.2 Permissions and CSP
```jsonc
"permissions": ["storage","contextMenus","scripting","activeTab","alarms","offscreen"],
"host_permissions": ["<all_urls>", "http://127.0.0.1/*"],
"content_security_policy": {"extension_pages":
  "script-src 'self' 'wasm-unsafe-eval'; object-src 'self'; worker-src 'self' blob:"}
```
- `<all_urls>` is needed for auto-translation and cross-origin iframes; justify it in store listings
  and offer an "on click only" mode using `activeTab`. Firefox MV3 host permissions are opt-in;
  detect missing grants and degrade to "translate this frame only".
- MV3 forbids remote code/`eval` in extension pages; bundle pdf.js and its worker. Drop
  `'wasm-unsafe-eval'` unless the pdf.js build needs WASM (JPEG2000).
- Page CSP doesn't stop the content script but blocks DOM resources it inserts. Use
  `scripting.insertCSS`/manifest `css`; use `blob:`/`data:` for images with skip-and-log fallback.
  Avoid `innerHTML` entirely (Trusted Types/XSS). `web_accessible_resources` only for page-loaded
  assets; the viewer is an extension page and needs none.
  ([CSP](https://developer.chrome.com/docs/extensions/reference/manifest/content-security-policy),
  [content scripts](https://developer.chrome.com/docs/extensions/develop/concepts/content-scripts))
## 2. Text translation engine
**Discovery.** (1) Pick a content root: `article`, `main`, `[role=main]`, else score blocks by text
length, paragraph count and link density; exclude nav/footer/aside. (2) `TreeWalker` (`SHOW_TEXT`)
rejects `script/style/noscript/template`, `pre/code/kbd/samp`, `textarea/input`,
`[contenteditable]`, `[translate=no]`, `.notranslate`, `aria-hidden`, our nodes, whitespace/URLs/
numbers and text <2 chars. (3) Group accepted nodes by nearest block container (computed display
block/flex/grid/list-item/table-cell) and send paragraphs, capped ~1,200 chars, split at sentence
boundaries. (4) Process viewport-first (`IntersectionObserver`, 300 px margin), yield every ~50
nodes to keep long tasks <50 ms.
`TreeWalker` does not cross shadow roots: recurse into `element.shadowRoot` when mode is `"open"`
([ShadowRoot](https://developer.mozilla.org/en-US/docs/Web/API/ShadowRoot)); closed roots are
inaccessible — document it, don't hack it. Slot content lives in light DOM, so dedupe with a
`WeakSet`.

| Mode | Mechanism | Trade-off |
|---|---|---|
| Bilingual (default) | Append `<pageglyph-tr lang=… dir=auto>` after the block | Safest for frameworks; adds height |
| Replace | Set `textNode.nodeValue` per node; keep identity | Preserves markup/listeners; can fragment |
| HTML mode | Not in v1 | Breaks listeners, Trusted Types, sanitization |
**Revert.** `WeakMap<Text,{original,hash}>` for text nodes; a `Set` of inserted nodes marked
`data-pg-owned`. Revert restores `nodeValue`, removes owned nodes, disconnects observers. Mutating
text nodes (not `innerHTML`) never destroys framework node references or listeners.
**SPA without loops.** One `MutationObserver` per document/shadow root on `childList`,
`characterData`, `subtree`, and `attributes` filtered to `src|srcset|style|class|hidden`. Debounce
200 ms; translate only visible, un-hashed nodes; wrap our writes in `withOwnMutations()` and ignore
owned targets; on re-render re-apply from cache by hash. Detect route changes and reset page state,
keeping the shared cache. ([MutationObserver](https://developer.mozilla.org/en-US/docs/Web/API/MutationObserver))
**Selection.** Debounced `selectionchange`; Shadow-DOM button near `range.getBoundingClientRect()`;
click opens a fixed clamped card (flip above if needed); also a `contexts:["selection"]` menu and
keyboard command. Don't auto-send unless "instant selection" is enabled. Restore focus; use
`aria-live="polite"`.
**Language detection.** Use `<html lang>`/`Content-Language` first; then
`chrome.i18n.detectLanguage` on a ≥200-char sample (short strings are unreliable,
[MDN](https://developer.mozilla.org/en-US/docs/Mozilla/Add-ons/WebExtensions/API/i18n/detectLanguage));
Firefox feature-detects it, else `POST /v1/detect`. Chrome 138+ provides on-device
LanguageDetector/Translator ([docs](https://developer.chrome.com/docs/ai/translator-api)) — an
optional offline fallback, desktop Chrome/Edge only. Skip when detected == target with confidence
>0.8; offer "translate anyway".
## 3. Images
| Source | Detect | Apply | Caveats |
|---|---|---|---|
| `<img>` | `currentSrc/src/srcset`, lazy `data-src` | Fetch displayed URL, translate, swap `src`, stash `srcset` | Same dimensions or layout shift; site JS reads `.src` |
| `<picture>` | `<source srcset/media>` | Swap inner `<img>`, disable sources, restore exactly | Preserve `media`/`type` |
| CSS background | `getComputedStyle`, parse `url()` | Save inline `background-image`, set translated URL | Skip sprites/icons <200×100 or `contain/cover` |
| Canvas | `toBlob`/`toDataURL` | Overlay `<img>` same box, `pointer-events:none` | Taint, animation, WebGL (§4) |
| SVG `<text>` | Text nodes in inline SVG | Set `textContent` on `<text>/<tspan>`, add `<title>` | No wrapping; may overflow |
| SVG as `<img>` | URL only | Server parses/replaces, returns PNG/SVG | No DOM access |

**Lazy/responsive.** Don't force-load offscreen images; observe `src/srcset/data-src/class` and
translate once intersecting and `complete && naturalWidth>0`. A translated image is one rendition,
so remove `srcset` while active and restore from a saved map.
**Overlay vs replace.** Replace for `<img>`/background: no stacking-context, z-index, transform,
`overflow:hidden` or clipping issues, and dimensions preserve layout. Overlay only for canvas,
inside the same transformed ancestor so CSS transforms apply. Page-coordinate overlays break under
zoom/`position:fixed`, so avoid them.
**Cache and loops.** Key = `sha256(bytes)+target+mode+pipelineVersion`. Extension: IndexedDB
`pg-images` with LRU eviction (~200 MB / storage pressure). Server: content-addressed
`GET /v1/cache/image/{hash}` with `ETag`, reused across tabs/pages. Mark elements with a `WeakSet` +
`data-pg-img`; ignore our own writes; when the site changes `src`, recompute and re-apply from
cache. Budget: 20 new images/min/tab, 4 concurrent uploads, downscale >2048 px to display size.
```
img/canvas → wait visible → sha256(bytes) → cache?
                                  ├─ hit  → apply cached blob, no request
                                  └─ miss → POST /v1/images → store blob+boxes → apply
```
## 4. Canvas / WebGL
`toDataURL()`/`getImageData()` throw `SecurityError` on a canvas tainted by a cross-origin image or
video drawn without CORS ([MDN](https://developer.mozilla.org/en-US/docs/Web/API/HTMLCanvasElement/toDataURL)).
Same-origin and CORS-enabled sources (`crossOrigin="anonymous"` + ACAO) are readable.

1. **Same-origin canvas** — read directly; `toBlob` is cheaper than `toDataURL`.
2. **Cross-origin image** — fetch bytes in the worker (host permission), pass the `ArrayBuffer` to
   the content script, create the `blob:` URL **in page context**, draw into a scratch canvas:
   same-origin, no taint. Creating it in the worker would taint the page canvas, and
   `URL.createObjectURL` is unavailable in workers.
3. **CORS host** — set `crossOrigin="anonymous"` before `src` if ACAO is served; never after load.
4. **`captureVisibleTab`** — untainted, viewport-only, ~2/s, includes overlays; last-resort opt-in.
5. **WebGL** — `readPixels` needs the backbuffer; `preserveDrawingBuffer:false` yields blank after
   compositing. Forcing it needs a MAIN-world `document_start` hook (page-CSP-sensitive): per-site
   opt-in later, not v1.
6. **DRM/blob video** — inaccessible; out of scope. Never bypass taint by re-fetching with page
   cookies: security regression and hotlink failures.
## 5. PDF translation
Chrome renders PDFs in a privileged viewer; content scripts cannot reach it, and MV3 removed
blocking `webRequest`, so cancellation tricks are gone. Firefox's pdf.js viewer is equally
privileged. Do not inject into either.

| Option | Chrome | Firefox |
|---|---|---|
| `chrome.mimeHandler` (`application/pdf`) | **151+**, URL preserved, embeds/`file://`, no double fetch | — |
| `webNavigation` + `tabs.update` | `.pdf` URLs only; misses content-type/POST/blob | — |
| `declarativeNetRequest` redirect | `.pdf` filter only, no response headers | — |
| Blocking `webRequest` redirect | unavailable | works, incl. response headers |
| Explicit "Open in PageGlyph" | always | always |

`mimeHandler` is the long-term Chrome path: register `application/pdf`, fetch the stream URL once,
call `abortAndFallbackToNativeHandler()` for encrypted/corrupt files
([docs](https://developer.chrome.com/docs/extensions/reference/api/mimeHandler)). Guard redirect
loops (the viewer URL contains the original `.pdf`).
**Recommended P2:** bundled pdf.js viewer + text-layer overlay.
1. Open via mimeHandler (Chrome 151+) or Firefox `webRequest` (opt-in), else explicit action.
2. Load `pdfjs-dist` (Apache-2.0) with worker, CMaps and standard fonts bundled.
3. Fetch the PDF in the extension page with host permission and `credentials:"include"`; fall back
   to the original tab on hotlink/referer failure.
4. `getTextContent()` → group items by baseline y, then lines into paragraphs by x/indent; batch
   translate via `/v1/translate`.
5. Render a positioned overlay. Default is a **translation panel below/beside the page** (no
   occlusion); "overlay" paints a readable box only on uniform backgrounds. Never edit the canvas.
6. Toggle original/translated, per-page progress, zoom-aware re-layout, selectable text.
7. Scanned PDFs (few text items) → offer server OCR/render (P3); never fail silently.
`pdf.js` is Apache-2.0 and safe to vendor ([repo](https://github.com/mozilla/pdf.js)); its old
Chromium router is MV2-only, don't reuse it.
## 6. Prior art and licenses
| Project | License | Learn (ideas only) |
|---|---|---|
| [immersive-translate old](https://github.com/immersive-translate/old-immersive-translate) | MPL-2.0 archived; current app closed; userscript AGPL-3.0-or-later | Bilingual styling, content detection, per-site rules |
| [TWP](https://github.com/FilipePS/TWP) | MPL-2.0 | Firefox-first page translation, bundled PDF viewer |
| [simple-translate](https://github.com/sienori/simple-translate) | MPL-2.0 | Minimal selection/popup UX, MV3 structure |
| [Read Frog](https://github.com/mengxi-ream/read-frog) | GPL-3.0 | Context-aware batching, display modes |
| [KISS Translator](https://github.com/fishjar/kiss-translator) | GPL-3.0 | Per-site rules, custom API plugins |
| [FluentRead](https://github.com/FluentRead/FluentRead) | GPL-3.0 | Image/manga pipeline, local models |
| [Linguist](https://github.com/translate-tools/linguist) | BSD-3-Clause repo; AMO says GPL-3.0 | Offline Bergamot path — **verify before reuse** |
| Trancy | Proprietary | UX only |
| [pdf.js](https://github.com/mozilla/pdf.js) | Apache-2.0 | PDF rendering/text layer — directly usable |
Apache-2.0 can consume MIT/BSD/Apache/MPL-2.0 (MPL is file-level copyleft; keep notices) but
**cannot include GPL-3.0/AGPL-3.0 code** without relicensing the whole work. The GPL projects above
are read-only references; implement clean-room and record provenance. Immersive Translate's license
history is disputed (MPL → AGPL → closed): treat it as all rights reserved and copy nothing.
## 7. Local server API
Base `http://127.0.0.1:8787/v1`; JSON UTF-8, RFC 9457 errors, `X-Request-Id` on every response.
```
POST /v1/pair   {"code":"ABCD-1234","client":"pageglyph-extension"}
  → {"token":"pg_…","expires_at":"2027-01-07T…","scopes":["translate","images","pdf"]}
```
`pageglyph serve` prints a short-lived pairing code; the extension exchanges it once and stores the
token in `chrome.storage.local` (never `sync`), sending `Authorization: Bearer pg_…`. 401 → clear
and re-pair; rotate/revoke from the CLI.
```
GET  /v1/health          → {"status":"ok","version":"0.1.0","model":"…"}
GET  /v1/capabilities    → {"languages":[…],"limits":{…},"features":["sse","images","pdf"]}
POST /v1/detect          {"texts":["…"]} → {"results":[{"lang":"fr","confidence":0.98}]}
POST /v1/translate
  {"source":"auto","target":"es","mode":"text","segments":[
     {"id":"s1","text":"Hello world","context":"page:example.com/article"}],
   "glossary_id":"default","domain":"tech"}
  → {"translations":[{"id":"s1","text":"Hola mundo","lang":"en"}],
     "cached":["s1"],"usage":{"input_chars":11,"latency_ms":42}}
POST /v1/translate/stream   same body, Accept: text/event-stream
  event: meta      data: {"request_id":"r_1"}
  event: segment   data: {"id":"s1","text":"Hola mundo"}
  event: done      data: {"usage":{…}}
  event: error     data: {"code":"upstream_timeout","retryable":true}
DELETE /v1/requests/{id}    → 204 (abort; also on client disconnect)
POST /v1/images   multipart file=<bytes>, options={"target":"es","mode":"replace",
                  "max_side":2048,"style":{"font_scale":1.0}}
  → {"hash":"sha256:…","width":800,"height":600,
     "blocks":[{"text":"…","translated":"…","box":[x,y,w,h]}],"image":"<base64 png>"}
GET  /v1/cache/image/{hash}?target=es  → image/png | 304 (ETag)
GET  /v1/cache/text/{hash}             → {"text":"…"} | 304
POST /v1/pdf/jobs multipart file=<pdf>, options={"target":"es","ocr":"auto"}
  → 202 {"job_id":"j_1","status_url":"/v1/pdf/jobs/j_1"}
GET  /v1/pdf/jobs/{id}         → {"status":"running","pages_done":3,"pages_total":10}
GET  /v1/pdf/jobs/{id}/result  → {"pages":[{"width":…,"image_url":"…","blocks":[…]}]}
DELETE /v1/pdf/jobs/{id}
```
Limits: 64 segments / 8,000 chars per batch; 12 MB image; 4 concurrent per token; text 120 s,
image 300 s, PDF job 30 min. Batch-first; streaming is an optimization.
**CORS/security.**
```
Access-Control-Allow-Origin: <echo if Origin matches ^(chrome|moz)-extension://…$>
Vary: Origin
Access-Control-Allow-Headers: authorization, content-type, idempotency-key
Access-Control-Allow-Methods: GET, POST, DELETE, OPTIONS
Access-Control-Max-Age: 600
```
Bind only `127.0.0.1`/`::1`; validate `Host` (DNS-rebinding defense); reject `Origin: http(s)://…`
(websites) and allow extension origins/no-Origin CLI. No `Allow-Credentials`; bearer only;
rate-limit per token. Cache key `sha256(source|target|normalized_text|glossary_hash|model|
prompt_version)`, SQLite-backed, `ETag`, `X-Cache: HIT|MISS`; `Idempotency-Key` dedupes in-flight
batches. Logs contain ids/sizes/latency/error codes — **never page text or image bytes**. SSE uses
`fetch` + `ReadableStream` (EventSource can't set `Authorization`), supports `Last-Event-ID`; if the
worker can't hold it, stream in an offscreen document (Chrome) or the Firefox event page.
## 8. UX specification
- **Styling:** translations inherit font/line-height/color; add a subtle left border or dotted
  underline only in translation-only mode; never override page fonts globally. Inject CSS variables
  (`--pg-accent`, `--pg-font-scale`) once per page.
- **Shadow DOM chrome** for toolbar/selection card/toasts: `all: initial` on the host, fixed
  positioning, max z-index, focus trap, ESC/click-outside.
- **Per-site settings:** auto-translate, target, display mode, font scale, excluded selectors,
  image/PDF toggles. `storage.sync` for settings only (Firefox sync included); never sync page text.
- **Font sizing:** `1em` default, scale 80–140%, min 12 px for translations, cap reader line length
  (~70ch).
- **RTL:** every translation node gets `lang` + `dir="auto"`; force `dir="rtl"` for ar/he/fa/ur;
  `text-align:start`; `unicode-bidi:plaintext` on mixed-direction lines.
- **Vertical CJK:** detect computed `writing-mode`; inherit `vertical-rl` for ja/zh/ko source blocks,
  but render Latin translations horizontally with `max-width` to avoid one-character columns;
  respect `text-orientation` and `line-break:strict`.
- **Accessibility:** correct `lang` (screen-reader pronunciation); keep originals in the a11y tree in
  bilingual mode; `aria-live="polite"` for selection results; visible focus; reduced-motion support;
  never signal state by color alone.
- **Undo:** per-page toggle (`Alt+Shift+T`), toolbar Revert, 5 s toast Undo; revert on navigation;
  global "Revert all tabs" in options.
- **Budgets:** first translation <800 ms p95 local; scan <50 ms p95 for 10k nodes; no task >50 ms;
  ≤20 MB/tab; ≤4 concurrent requests; 200 ms mutation debounce; images near viewport only; abort
  in-flight requests on navigation.
## 9. Build tooling and CI
**Recommendation: TypeScript (strict) + WXT + Vite + pnpm.** WXT gives file-based entrypoints,
per-browser manifests, Chrome/Firefox/Edge targets, zip/Firefox-source zip and `wxt submit`. CRXJS is
a good Vite plugin but Chromium-first with no packaging; plain ES modules lose types and manifest
automation ([WXT](https://wxt.dev/), [CRXJS](https://crxjs.dev/guide/introduction/)).
- Keep the exit cost low: call `chrome.*`/`browser.*` directly, keep the manifest readable, avoid
  framework storage/messaging wrappers. Vanilla TS UI; no React in content scripts.
- Layout: `entrypoints/{background,content,viewer,popup,options}`, `src/core` (scanner, renderer,
  cache), `src/api`, `src/ui`, `src/pdf`.
- Tests: Vitest for segmentation/cache/hash; Playwright with persistent Chromium/Firefox profiles;
  fixtures for SPA, iframes, Shadow DOM, RTL, vertical CJK.
- CI: typecheck + lint (Biome/ESLint) → unit → build chrome/firefox → Playwright → `web-ext lint` →
  artifacts. Tag releases: `web-ext sign` for Firefox; `chrome-webstore-upload-cli` or `wxt submit`.
- Manifest: Chrome `minimum_chrome_version:"121"`; Firefox `strict_min_version:"121"` (140+ for
  built-in data consent), Gecko ID, `data_collection_permissions:{required:["none"]}`.
- Bundle: content script <150 KB gzip (pdf.js excluded, lazy-loaded in the viewer only).

## 10. Risks and mitigations
| Risk | Impact | Mitigation |
|---|---|---|
| Site breakage from DOM mutation | High | Bilingual default; text-node replace only; never replace containers; per-site kill switch |
| React/Vue re-render overwrites | High | Hash + observer re-apply from cache; owned markers; no innerHTML |
| Huge-page performance | High | Viewport-first, batching, yielding, caps, idle scheduling |
| CSP / Trusted Types | Medium | `scripting.insertCSS`, blob/data fallback, no innerHTML/MAIN world |
| Tainted/cross-origin images | Medium | Worker fetch + page-context blob; skip DRM; opt-in capture |
| PDF interception gaps | Medium | mimeHandler + explicit action; document content-type/POST limits |
| Chrome 151+ dependency | Medium | Feature-detect; explicit viewer fallback |
| Local server auth/CSRF/rebinding | High | Loopback bind, Host check, bearer, origin allowlist, no credentials |
| SW terminated mid-request | Medium | Short batches, persisted queue, retries, offscreen for SSE |
| Firefox host prompts | Medium | Per-site grant flow, clear value, activeTab mode |
| Fragmented translation context | Medium | Paragraph batching, context, glossary, do-not-translate rules |
| License contamination | High | Dependency allowlist; GPL/AGPL reference-only; NOTICE |
| RTL/vertical/a11y regressions | Medium | `lang`/`dir`, writing-mode tests, manual SR pass |

## 11. Phased plan
**P0 — Skeleton (1–2 weeks).** WXT + TS, MV3 manifests, background router, scanner, bilingual
renderer, text-node revert, typed API client, mock server, selection popup, options, CI.
**P1 — Page translation beta (3–4 weeks).** Server integration (auth, batching, cache), SPA observer
and route resets, iframes, open Shadow DOM, per-site settings, language detection, RTL/vertical CJK,
a11y pass, Playwright fixtures, performance budgets.
**P2 — Images + PDF (4–6 weeks).** `<img>`/`<picture>`/CSS backgrounds with hash cache and re-apply;
canvas overlay (opt-in); inline SVG text; bundled pdf.js viewer, Chrome mimeHandler + Firefox
webRequest + explicit action, text-layer grouping/overlay; PDF job API for OCR/render preview.
**P3 — Polish (ongoing).** SSE via offscreen document, streamed segments, server-side
layout-preserving PDF/OCR, glossary/domain presets, sync settings, store submissions, UI
localization.
**Gates:** P1 ships only if revert is lossless on React/Vue fixtures and p95 first translation
<800 ms; P2 ships only if PDF text is selectable and images cause no layout shift >1 px in fixtures.
## 12. References
- Chrome: [service workers](https://developer.chrome.com/docs/extensions/develop/concepts/service-workers/lifecycle),
  [content scripts](https://developer.chrome.com/docs/extensions/develop/concepts/content-scripts),
  [CSP](https://developer.chrome.com/docs/extensions/reference/manifest/content-security-policy),
  [mimeHandler](https://developer.chrome.com/docs/extensions/reference/api/mimeHandler)
- Cross-origin change: [Chromium security note](https://www.chromium.org/Home/chromium-security/extension-content-script-fetches)
- LNA: [Chrome blog](https://developer.chrome.com/blog/local-network-access),
  [chromestatus](https://chromestatus.com/feature/5152728072060928)
- Firefox: [background](https://developer.mozilla.org/en-US/docs/Mozilla/Add-ons/WebExtensions/manifest.json/background),
  [MV3 migration](https://extensionworkshop.com/documentation/develop/manifest-v3-migration-guide/),
  [i18n.detectLanguage](https://developer.mozilla.org/en-US/docs/Mozilla/Add-ons/WebExtensions/API/i18n/detectLanguage)
- DOM: [TreeWalker](https://developer.mozilla.org/en-US/docs/Web/API/Document/createTreeWalker),
  [MutationObserver](https://developer.mozilla.org/en-US/docs/Web/API/MutationObserver),
  [ShadowRoot](https://developer.mozilla.org/en-US/docs/Web/API/ShadowRoot),
  [canvas taint](https://developer.mozilla.org/en-US/docs/Web/API/HTMLCanvasElement/toDataURL)
- Built-in AI: [Translator API](https://developer.chrome.com/docs/ai/translator-api) · PDF:
  [pdf.js](https://github.com/mozilla/pdf.js)
