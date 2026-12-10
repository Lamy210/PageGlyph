# Changelog

## [0.1.39] — 2026-12-11

### Notes

- HTTP endurance with real translation completed: 2130s, 106 requests,
  0 errors, no monotonic RSS growth (see benchmark record).
- Firefox extension E2E remains blocked by Marionette navigation
  restrictions (verified attempts documented); the Firefox web-UI smoke
  test remains the Firefox coverage.

## [0.1.38] — 2026-12-11

### Added

- Ruled-table structure extraction: morphological ruling-line detection
  with coverage filtering and OCR-line-to-cell assignment.
- Manga panel detection (large rectangular borders) with right-to-left
  panel ordering, gated to manga/webtoon templates or majority-vertical
  pages in the pipeline.

### Notes

- Firefox extension E2E via Selenium is blocked by Marionette navigation
  restrictions (verified); the Firefox web-UI smoke test remains the
  Firefox coverage. See the release notes.

## [0.1.37] — 2026-12-10

### Added

- Virtual deskew in grouping: median baseline slant (2-20 degrees) is
  corrected in coordinates only, restoring original geometry for rendering.
  Skewed receipt rows rebuild correctly; level pages are unchanged.

### Notes

- CoreML with static input shapes measured slower than CPU (dynamic-shape
  fallbacks persist); not adopted.
- INT8 dynamic quantization of PP-OCRv6 small: no speedup and a character
  regression on vertical text; not adopted.

## [0.1.36] — 2026-12-10

### Fixed

- Ollama model installs now verify the pulled manifest digest against the
  catalogued SHA-256 pin (Hy-MT3-1.8B, Gemma 4 12B/E4B) and refuse mismatches.

### Notes

- RapidOCRLite PoC: no Pareto win over RapidOCR on the manga benchmark
  (937ms vs 929ms) and alpha status; not adopted.
- Receipt deskew measured ~0 degrees on skewed CORD receipts (failure is
  faded thermal print/baseline drift, not rotation); virtual deskew not
  implemented.

## [0.1.35] — 2026-12-10

### Added

- JaWildText adapter support (Apache-2.0): board-VQA signs, handwriting OCR
  and receipt KIE subsets in the common manifest; 90-image evaluation
  recorded (detection recall 0.89, handwriting CER 0.086).
- CORD evaluation expanded to the full 100-image validation split
  (detection recall 0.812, total-field accuracy 0.61).

### Notes

- CRAFT detector PoC: its score map fires on the ornamental book title
  where PP-OCR returns 0 boxes; recognition of Fraktur lettering remains
  the bottleneck, so no detector swap was adopted.
- NDLOCR-Lite PoC: excellent on Japanese handwriting/documents in an
  isolated venv; not integrated (heavy deps, separate model hosting).

## [0.1.34] — 2026-12-10

### Added

- Dataset adapters for JaWildText (Apache-2.0): board VQA signs, handwriting
  OCR and receipt KIE subsets converted to the common manifest; first
  18-image evaluation recorded (detection recall 0.89, handwriting CER 0.086).
- Receipt/table row reconstruction in grouping: aligned label/value columns
  are re-paired per row instead of being read down each column.
- Hybrid OCR fallback to the fast engine when the robust engine finds no text.

### Notes

- Det/rec hybrid PoC: bundled Small+Small remains Pareto-optimal
  (tiny-det CER 0.33, medium-det 0.11 at 8x time on the tuning subset).
- Manga-OCR (torchless ONNX) recognizer reads Japanese vertical/horizontal
  crops accurately but needs detector crops and adds a ~400MB model; not
  adopted without measurable headroom on available data.

## [0.1.33] — 2026-12-10

### Added

- Dataset adapters for CORD (CC BY 4.0) and ICDAR 2015 into a common
  evaluation manifest, plus a detection/CER/field benchmark runner.
  CORD validation subset: detection recall 0.867, total-field accuracy 0.583.
- OCR engine diagnostics (raw boxes / dropped reasons) on the diagnostics
  endpoint, distinguishing detection from recognition failures.
- Hybrid OCR fallback: when the robust engine finds nothing, the fast
  engine gets one attempt (accepted only when it finds text).

### Notes

- Det/rec hybrid PoC: bundled Small+Small remains Pareto-optimal
  (tiny-det, medium-det and medium-rec mixes measured worse or slower).
- Manga-OCR/handwriting-specific models were not adopted: they need a torch
  dependency (~200MB) and suitable real evaluation data this corpus lacks.

## [0.1.32] — 2026-12-10

### Added

- OCR engine diagnostics (raw boxes, kept, dropped-empty/low-score, max
  score, hybrid route) exposed on the diagnostics endpoint, so detection
  failures are distinguishable from recognition failures.
- Real-photo evaluation set grows to 9 licensed images (Swiss printed
  receipt, 1918 cursive note, Kabukichō neon street) with transcribed
  references.

### Fixed

- Field extraction from real failures: case-insensitive company hints,
  postal codes no longer match phone substrings, dot-format dates,
  decimal-comma amounts, same-row bold total amounts, per-line phone search.
- Classification: usable-text guard, labelled short phone numbers count as
  business cards, screenshot top-band rule requires in-band text, circular
  contours no longer count as rectangular regions.
- `detect_quad_detailed` exposes detection method (approx/hull/none).

### Notes

- Det/rec hybrid PoC: bundled Small+Small remains Pareto-optimal
  (tiny-det CER 0.33, medium-det 0.11 at 8x time, medium-rec = Small CER at
  2x time). PP-OCRv6 Medium not adopted.
- Ornamental gold lettering and cursive handwriting remain genuine OCR gaps
  (documented with variant experiments).

## [0.1.31] — 2026-12-10

### Added

- Real-photo evaluation fixtures (licensed Wikimedia CC/PD images) with
  hand-transcribed references, plus recorded classification/OCR/quad results.

### Fixed

- Field extraction: company hints are case-insensitive (`LTD.`), and postal
  codes no longer match phone-number substrings.
- Classification: circular contours no longer count as rectangular regions,
  the screenshot top-band rule requires text in the band, and labelled short
  phone numbers classify as business cards.
- `detect_quad_detailed` exposes detection confidence (approx/hull/none).

### Notes

- PP-OCRv6 Medium measured worse than Small on the tuning corpus
  (CER 0.053 vs 0.025, vertical regression); not adopted. See PoC record.

## [0.1.30] — 2026-12-10

### Added

- Rule-based image-kind classification (business card, receipt, manga,
  screenshot, sign, document, unknown) from profile + OCR signals, exposed
  on the diagnostics endpoint.
- Synthetic business-card/receipt/sign corpus with GT fields; field
  exact-match measured at 1.0 on the synthetic set.
- Grouping precision/recall/F1 in OCR evaluation (0.988 on both corpus
  splits after the paragraph-leading fix).
- Document quadrilateral fallback (convex hull) and quad IoU helper;
  rotated/perspective documents recover at IoU > 0.85 in tests.

### Fixed

- Paragraph leading up to ~2.2x line height now groups into one block
  (grouping F1 0.838 → 0.988, CER unchanged).
- Postal-code extraction no longer matches phone-number substrings.

## [0.1.29] — 2026-12-10

### Added

- Image quality profile (blur/contrast/noise/polarity flags), document
  quadrilateral rectification and hybrid deskew utilities, and rule-based
  structured field extraction (company, postal code, phone, email, date,
  total) with provenance. All opt-in; diagnostics exposes them additively.
- Grouping precision/recall/F1 in OCR evaluation with GT regions in the
  corpus manifests.

### Fixed

- Vertical bubbles no longer merge with distant captions below them
  (mixed-orientation grouping now uses the shorter line's height).

## [0.1.28] — 2026-12-10

### Added

- Durable PDF job checkpoints: completed pages persist under the job directory
  and `POST /api/v1/translate/pdf/jobs/{id}/resume` reuses them after failure
  or cancellation.
- Deterministic 36-image synthetic OCR corpus (24 tuning + 12 held-out eval)
  with grouped CER recorded per layout.

### Fixed

- Vertical reading order no longer flips when a full-width caption spans the
  columns; vertical fallbacks sort right-to-left.
- OCR evaluation now scores grouped reading order, and the vertical fixture's
  ground-truth order matches Japanese reading order (previous CER was
  inflated by evaluation bugs, not OCR errors).

### Notes

- CoreML execution provider measured slower than CPU on larger images
  (dynamic-shape fallbacks) and is not adopted; see the PoC record.
- Translation batch sizes 4–32 measured within noise on Hy-MT3; no default
  change.

## [0.1.27] — 2026-12-10

### Security

- Web proxy and image fetches now pin the validated IP at connect time: DNS is
  resolved and checked inside the connection backend and only validated IP
  literals are dialed, while the hostname remains the TLS SNI/cert name, Host
  header and pool origin. A rebinding second resolution is rejected with 403
  before any request is sent.
- Translator HTTP clients use the same pinned transport (local endpoints stay
  allowed); blocked resolutions surface as 403s instead of leaking requests.
- Block NAT64-embedded and multicast addresses, and report invalid URL ports
  as 400 FetchErrors instead of 500s.
- Oversized chunked JSON bodies now return 413 (not 400) on every JSON route.
- PDF job metadata/results are fsynced; shutdown uses one global deadline,
  rejects new jobs, and marks unfinished jobs failed explicitly. Result
  downloads read under the store lock so delete/prune cannot race the open.
- MLX completeness now validates config JSON and safetensors headers/index
  shards, installs pin Hugging Face revisions, replace-with-rollback is atomic,
  and recommendations skip gated/temp directories.
- Render-cache hits restore groups/lines (PDF box counts and monitor stay
  correct); content digests include EXIF/ICC metadata.

### Added

- Segment-ID translation contract: structured providers receive stable IDs and
  their responses are validated for missing, duplicate, unknown, reordered or
  empty segments, with per-segment retry and no caching of rejected batches.
- Translator cache identity now includes endpoint, decoding settings, extra
  body fingerprint and prompt version.
- HTTP clients are reused per translator; Ollama raw responses record load,
  prompt-eval and eval durations in translation usage. Segment-ID mode is
  opt-in (`translate.segment_ids`) because it measured ~2x output tokens/time
  on Hy-MT3; see the 2026-12-10 P1 baseline.
- Region-level OCR evaluation: ground-truth boxes and reading order in
  `fixtures/ocr-eval.jsonl`, with detection recall/precision and pairwise
  reading-order accuracy in `scripts/eval_ocr.py`.
- A Firefox web-UI smoke E2E (`extension/tests/firefox-smoke-e2e.mjs`).

## [0.1.26] — 2026-12-10

### Fixed

- Bound PDF background jobs by active/queued counts and TTL, make
  cancel-vs-complete transitions atomic, and allow deleting terminal jobs.
- Serialise PDFium access, validate DPI and rendered pixel counts before
  allocation, and render pages one at a time instead of holding every bitmap.
- Reject oversized request bodies before routes read them, including streamed
  bodies without `Content-Length`.
- Fix MLX model installation paths for dotted aliases and reject incomplete
  conversion directories.
- Translation and render caches now include the operator model revision,
  temperature, batch/strategy settings, glossary and context, so replacing
  weights or decoding settings cannot reuse stale output.
- OCR cache keys include `line_reocr` and `vertical`; cached rendered images
  honour `cache.store_images`, and OCR/image tables have non-zero default caps.
- Reject empty translation segments instead of caching them, and validate the
  native output format before rendering.
- Block CGNAT/cloud-metadata addresses and stop outbound clients from inheriting
  proxy environment variables.
- Reject local file-path inputs on public servers (including ImageTrans and
  `/v1/ocr`) and require the token for ImageTrans on a public server.
- Check decoded image dimensions before `Image.load()` to avoid large
  decompression-bomb allocations.
- MLX installs download pre-quantised repositories atomically, validate weights
  and tokenizer, skip WebLLM/partial directories, and enforce gated models.
- PDF output is assembled page by page instead of holding every decoded page in
  memory, and PDF job routes reject cross-origin web pages.
- ImageTrans `apis` hosts are validated (private hosts are rejected on a public
  server), and `/v1/translate` now forwards its glossary to the translator and
  cache key.

### Changed

- The browser extension retries 429/503 responses within a bounded delay using
  `Retry-After` (Chrome and Firefox).

## [0.1.25] — 2026-12-10

### Added

- Durable PDF background jobs: create, list, status, cancel and download under
  `/api/v1/translate/pdf/jobs`. Metadata and results persist across restarts;
  unfinished jobs are marked failed explicitly.
- `GET /api/v1/models` exposes the model catalogue with licence, revision,
  languages, precision, quality profile and approved/experimental/gated status.
- Held-out synthetic evaluation fixtures under `fixtures/eval/`, plus
  two-column and ruby-annotation tuning fixtures.
- Benchmark reports record per-stage RSS deltas in addition to timings.
- A PDF background-job ADR and change proposal.

## [0.1.24] — 2026-12-10

### Added

- Bounded OCR, translation and render execution with `jobs.*` settings. Excess
  work receives 429 or 503 with `Retry-After` instead of growing an unbounded
  queue.
- Client disconnect and request timeout cancel a job at the next stage boundary;
  late results are discarded.
- Per-stage queue, active, completed, cancelled and rejected counts are exposed
  on `/api/v1/status` and `/metrics`.
- Benchmark reports now record the git revision, model digest, OCR identity,
  image digests, runtime versions, cache mode, warm-up/repeat counts, per-stage
  p50/p95 and failures.
- A deterministic, model-free quality gate runs in CI, and
  `fixtures/benchmark-manifest.json` separates tuning from held-out evaluation
  documents.

## [0.1.23] — 2026-12-10

### Security

- Administration endpoints (`/api/v1/config`, `/status`, `/cache/*`,
  `/diagnostics/*`) now require a trusted `Host` and reject cross-origin or
  `null` origins, so a web page cannot read configuration, clear the cache or
  use a DNS-rebinding host against a loopback server.
- A public server now requires the API token for every request, including
  loopback-looking requests through a same-host reverse proxy.
- Outbound page and image fetches validate the connected peer address before
  reading the body, closing the DNS-rebinding window left by pre-connect
  resolution. Add `server.allowed_hosts` for additional administration hosts.

### Fixed

- PDF and other in-memory pages no longer share OCR or rendered-image cache
  entries. Cache keys use a content digest that falls back to decoded pixels
  when no source bytes exist.
- Batch translation rejects an over-long model response instead of silently
  truncating it, so translations cannot be assigned to the wrong segment.
- A per-request `output_format` is part of the render cache key, so a PNG
  request cannot receive a cached JPEG.
- OCR cache keys include the backend model/runtime identity, an operator
  revision and the preprocessing version, so replacing weights or preprocessing
  cannot reuse stale OCR lines.

## [0.1.22] — 2026-12-09

### Fixed

- Starting a whole-page translation closes the selection popup so it cannot
  show stale text over the translated page.
- Escape closes the selection popup from inside the page.
- The selection popup exposes `role`/`aria-live` and labelled buttons for
  assistive technology.

### Changed

- The selection E2E also checks that Escape closes the popup.


## [0.1.21] — 2026-12-09

### Added

- Selection translation: select text on a proxied page and use the popup
  **Translate** button to get a translation of just that passage. The page is
  left untouched. Enable or disable it with **Translate selected text** in the
  settings panel.
- A local selection-translation E2E.

## [0.1.20] — 2026-12-09

### Added

- Bilingual translations are rendered as a block with an accent border so they
  are visually distinct from the original text.

### Fixed

- Text translation reports `0/N` progress as soon as a batch starts instead of
  waiting for the first batch to finish.


## [0.1.18] — 2026-12-09

### Added

- Generic text-page translation: source language from `<html lang>` (with a
  server-side script fallback), viewport-first translation order, a target
  language quick switch in the toolbar, a page-loading overlay, translation
  button state, progress/elapsed display and Cmd/Ctrl+Enter / Escape shortcuts.
- A local English→Japanese generic text E2E.


## [0.1.17] — 2026-12-09

### Removed

- Removed the site-specific manga reader adapter, its API endpoints, reader UI,
  tests and docs. The web UI now uses only the generic reverse proxy; sites that
  block proxying may need the browser extension or a future domain-agnostic
  headless-browser mode.


## [0.1.16] — 2026-12-09

### Added

- Visible progress for long operations: a toolbar spinner with elapsed seconds
  and a progress bar, a reader progress bar with an activity line and compact
  event log, a per-page "OCR + translation Ns" overlay, and image/background/
  canvas/SVG stage labels.

### Fixed

- Translate visible no longer queues every page before lazy images have layout;
  it prefetches only the first few pages until the page heights are known.
- Reader completion logging no longer fails on an undefined formatter (the page
  was translated but marked as failed).

## [0.1.15] — 2026-12-09

### Fixed

- Chapter lists use readable light text on the dark list surface, and chapter
  rows show the scanlation group so duplicate chapter numbers are
  distinguishable.

## [0.1.14] — 2026-12-09

### Added

- Manga title pages (`/title/<uuid>`) open a chapter list with a language
  selector; the chapter reader has a Chapters button to return to it.
- Manga feeds are paginated 500 chapters at a time (up to 3000), so large
  titles and neighbor discovery no longer stop at the first page.

### Fixed

- Page translation cancellation and timeouts now set a cooperative cancel event;
  the pipeline checks it between OCR, translation, render and cache write.

## [0.1.13] — 2026-12-09

### Fixed

- The web proxy decodes HTML with the page's `<meta charset>` before the HTTP
  header, so Shift-JIS and other legacy Japanese pages no longer turn into
  mojibake.
- The shell creates the `/web` session cookie before loading the proxy or a
  chapter, so token-protected deployments can load iframe pages and original
  images.
- The URL bar and current history entry update to the final URL after a proxy
  redirect.
- Manga metadata parsing tolerates a missing or non-object title map.
- Image type sniffing also recognises BMP and TIFF when the CDN omits
  `Content-Type`.

## [0.1.12] — 2026-12-09

### Fixed

- Manga API redirects are now validated hop-by-hop, closing an SSRF path
  where a redirect could reach a loopback/private address.
- The chapter reader stops auto-translation when showing Original, never
  attaches a translated blob to a page after a chapter change, and avoids
  evicting pages that are currently visible.
- Manga chapter/neighbor caches are bounded (256 entries) instead of growing
  without limit.
- Neighbor discovery preserves the API feed order, which is correct for titles
  that mix volumes and volume-less chapters.
- The proxy bridge tolerates malformed link URLs instead of throwing.

## [0.1.10] — 2026-12-08

### Added

- Manga chapter reader in the web UI. Chapter URLs open a native reader
  backed by a public manga API (the site's browser challenge blocks the
  proxy), with lazy per-page OCR/translation, page status, per-page and global
  original/translated switching, cancel and re-translate. Images are fetched by
  the local server; media type is sniffed when the CDN omits `Content-Type`.
- Reader navigation: previous/next chapter from the manga feed, page jump,
  PageUp/PageDown, Home/End, per-page translate/retry, and a 24-page translated
  blob cap with oldest-page eviction.

## [0.1.9] — 2026-12-08

### Added

- Browser OCR lab at `/web/lab`: PaddleOCR.js (PP-OCRv6 small) with local
  models, WASM SIMD and WebGPU backends, capability detection, an adaptive
  backend router, server-OCR comparison and CER/timing metrics. Images stay in
  the browser; only recognized text is sent for translation.
- Optional vendor build (`scripts/vendor-browser-ocr.mjs`) for the SDK, ONNX
  Runtime Web binaries and model tars (gitignored).

## [0.1.8] — 2026-12-08

### Added

- Browser-like web UI at `/web`: a reverse proxy with `<base>` URL preservation,
  a sandboxed iframe and a nonce-validated postMessage bridge. It translates
  text, images, CSS backgrounds, canvas and SVG in place, supports
  original/translated switching, reprocessing, cancel, dynamic content and
  link routing. Private fetch is off by default (SSRF guard).
- Optional WebLLM (WebGPU) translation in the web UI, with consent and server
  fallback. OCR remains server-side.

## [0.1.7] — 2026-12-08

### Added

- Optional in-browser translation: bundled WebLLM (WebGPU) and an optional
  Transformers.js/WASM adapter, with explicit model-download consent and
  automatic fallback to the local server. Verified with WebLLM
  (`Qwen2.5-0.5B`, WebGPU, offscreen) and with Transformers.js/WASM
  (`Xenova/opus-mt-ja-en`, headless Chromium). See `docs/browser-ai.md`.
- The extension translates the viewport and a 600 px prefetch band first, then
  the rest of the page, so the first visible text appears sooner. An optional
  `lazyTranslate` setting defers off-screen text until it is scrolled into view.

## [0.1.6] — 2026-12-08

### Added

- `/api/v1/fetch-image` lets the extension translate cross-origin page images
  that lack CORS headers. It is HTTP(S)-only, blocks private/loopback/reserved
  addresses by default, re-validates redirects, and caps content type, size and
  redirect count. Set `server.allow_private_image_fetch` to opt into private
  hosts.
- The extension validates image URLs, content types and a 20 MB limit before
  fetching, then falls back to the local server for CORS-blocked images.
- Multi-column reading order: groups are read column-by-column when a clear
  vertical gutter is present (left-to-right for horizontal text, right-to-left
  for vertical CJK).

### Fixed

- Grouping OCR lines no longer compares every pair (O(n²)); a spatial index
  makes a 2,000-line page ~69× faster while producing the same groups.
- Long translations no longer silently lose text: the typesetting box grows
  into a speech-bubble interior, then shrinks below the preferred minimum, and
  only a pathological box falls back to the smallest size.
- Cache entry caps are now enforced: translations use
  `translate.cache_max_entries` (default 200,000), and images/OCR can be bounded
  with `cache.max_image_entries` / `cache.max_ocr_entries`. The oldest rows are
  evicted first.
- Mask dilation scales with the local glyph height
  (`image.mask_dilation_ratio`, default 0.12), reducing halos on large text and
  line-art damage around small text.
- Text-removal masks use Otsu + connected-component filtering instead of a
  single median-distance threshold. On noise/screentone backgrounds the masked
  area drops by 31–64 % while clean pages stay equivalent, so less artwork is
  erased. Falls back to the previous mask for blank/low-contrast boxes.

All notable changes to PageGlyph are documented here. Format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow
[Semantic Versioning](https://semver.org/).

## [0.1.5] — 2026-12-08

### Added

- `server.status_preview` switch (hide Active source/target previews when
  screen sharing).
- Persistent per-page timing statistics in SQLite (Clear cache resets them).
- External/stylesheet CSS background images are translated, with exact inline
  style restoration on revert.
- Optional line-level re-OCR for Latin text in very long tiled strips
  (Vision/hybrid path; fixes small-caps B/E-style errors).

### Fixed

- Unicode-only page text is no longer skipped by the extension.
- Auto-translate domains now run.
- Canvas position restoration and relative background URLs.
- PDF rendering is sequential for PDFium safety.
- Corrupt rendered-image cache metadata is recomputed.

## [0.1.4] — 2026-12-08

### Fixed

- **Japanese-only pages were skipped by the extension** because the text filter
  used ASCII `\W`; Unicode letters/numbers are now accepted.
- Per-site auto-translation now actually runs after load (the saved domain list
  was previously unused).
- Canvas overlays restore the exact original inline `position`.
- Relative CSS background URLs are resolved against the page URL.
- PDF pages are rendered sequentially because PDFium objects are not safe to
  share across threads.
- Corrupt/partial rendered-image cache metadata falls back to recomputation.
- `/v1/models` no longer initialises a translation model just to list the model.
- Remove a duplicate target-language option in the extension popup.

## [0.1.3] — 2026-12-08

### Added

- Per-image diagnostics endpoint (`/api/v1/diagnostics/image`) with OCR lines,
  confidence, groups, stage timings and optional annotated JPEG.
- Workbench **Diagnostics** tab for inspecting OCR, translations, timings and
  the annotated overlay in the browser.
- Active status details: image size, source/target language, OCR/group counts,
  source and translated previews, and PDF page progress.
- Per-page statistics: active elapsed seconds, recent pages/per-page time, and
  average/p50/max seconds per page.
- Page-context translation mode (no glossary required): a page-level consistency
  instruction for names, ranks, honorifics and tone.
- `scripts/compare_models.py` for local per-image A/B model comparisons.
- OCR evaluation (`scripts/eval_ocr.py`) and character-level translation F1.
- `docs/diagnostics.md` describing status, accuracy and performance checks.

### Fixed

- Diagnostics bypass image/OCR/translation caches for fresh inspection.
- Status cleanup on client cancellation; page statistics exclude cached pages.
- Status endpoint no longer initialises a translation model just to answer.

## [0.1.2] — 2026-12-08

### Fixed

- Long webtoon strips are OCR'd in overlapping native-resolution tiles. This
  fixes B/E substitutions on tall webtoon pages (`PIP THB SUN RSB` →
  `DID THE SUN RISE`).
- `ocr.provider = "hybrid"` uses Apple Vision for Latin-only portrait images.
- Render cache keys change with the version, so the fix cannot be masked by an
  older cached translation.

## [0.1.1] — 2026-12-08

### Added

- Live `/status` dashboard and `/api/v1/status` with active OCR → translate →
  render stages, recent requests, cache counters and engine information.
- Gemma 4 12B / E4B / 26B-A4B in the model catalogue (Ollama); automatic
  thinking-off (`reasoning_effort: none`) for Gemma 4 translation.
- Local Gemma 4 comparison and Apple M4 benchmarks.
- Gemini OpenAI-compatible base URL (`/v1beta/openai`) support.
- Vertical-source bubble grouping and horizontal typesetting fixes.

## [0.1.0] — 2026-12-08

First public preview: ImageTrans-compatible server, image pipeline, local
OCR/translation backends, PDF/batch translation, workbench and browser
extension.
