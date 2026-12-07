# Changelog

All notable changes to PageGlyph are documented here. Format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow
[Semantic Versioning](https://semver.org/).

## [0.1.2] — 2026-12-08

### Fixed

- Long webtoon strips are OCR'd in overlapping native-resolution tiles. This
  fixes B/E substitutions on tall long webtoon pages (`PIP THB SUN RSB` →
  `DID THE SUN RISE`).
- `ocr.provider = "hybrid"` uses Apple Vision for Latin-only portrait images.
- Render cache keys now change with the version, so the fix cannot be masked by
  an older cached translation.

## [0.1.1] — 2026-12-08

### Added

- Live Active details: image size, languages, OCR/group counts, source and
  translated previews, PDF page progress.
- Per-page stats: active elapsed seconds, recent pages/per-page time, and
  average/p50/max seconds per page.
- Page-context translation mode (no glossary required) and
  `scripts/compare_models.py` for local A/B model comparisons.
- Per-image diagnostics endpoint (`/api/v1/diagnostics/image`) with OCR lines,
  confidence, groups, stage timings and optional annotated JPEG.
- Workbench **Diagnostics** tab for uploading an image and inspecting OCR,
  translations, timings and the annotated overlay in the browser.
- OCR evaluation (`scripts/eval_ocr.py`) and character-level translation F1.
- `docs/diagnostics.md` describing status, accuracy and performance checks.
- Live `/status` dashboard and `/api/v1/status` with active OCR → translate →
  render stages, recent requests, cache counters and engine information.
- Gemma 4 12B / E4B / 26B-A4B in the model catalogue (Ollama); automatic
  thinking-off (`reasoning_effort: none`) for Gemma 4 translation.
- Local Gemma 4 comparison and Apple M4 benchmarks.
- Gemini OpenAI-compatible base URL (`/v1beta/openai`) support.
- Vertical-source bubble grouping and horizontal typesetting fixes.

## [Unreleased]

### Fixed

- Long webtoon strips (e.g. 690×8785) are now OCR'd in overlapping
  native-resolution tiles instead of being downscaled to 3000 px, which caused
  B/E substitutions such as `PIP THB SUN RSB`.
- `ocr.provider = "hybrid"` now uses Apple Vision for Latin-only text even on
  portrait images.

### Added

- ImageTrans-compatible HTTP API (`/translate`, `/translateRegion`, `/list`,
  `/version`, compatibility pages, CORS/private-network headers).
- OpenAI-compatible API (`/v1/chat/completions`, `/v1/models`,
  `/v1/translate`, `/v1/ocr`).
- Local image pipeline: RapidOCR/PP-OCRv6, Apple Vision and Tesseract backends;
  bubble grouping; batched translation; OpenCV text removal; Pillow typesetting.
- MLX, Ollama, OpenAI-compatible and identity translation backends.
- Gemma 4 12B/E4B/26B-A4B catalogue entries and automatic thinking-off handling
  for local Gemma 4 translation.
- SQLite OCR/translation cache.
- Scanned PDF translation with PDFium and batched image translation.
- Workbench UI and CLI (`serve`, `translate`, `ocr`, `pdf`, `doctor`, `config`).
- OpenSpec requirements and ADRs; licence research; security policy; CI.

## [0.1.0] — TBD

First public preview.
