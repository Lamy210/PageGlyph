# P0 — ImageTrans-compatible local translation server

## Why

The first usable milestone is a server that the official ImageTrans browser
extension can point at and use immediately, with a fully local OCR/translation
pipeline behind it.

## What changes

- New Python package `pageglyph` with FastAPI app.
- ImageTrans-compatible `/translate`, `/translateRegion`, `/list`, `/version`,
  `/settings`, `/translator`, `/scantranslator`, CORS/private-network support.
- OpenAI-compatible `/v1/chat/completions`, `/v1/models`, `/v1/translate`,
  `/v1/ocr`.
- Local pipeline: RapidOCR/Vision OCR → bubble grouping → batched translation →
  OpenCV text removal → Pillow typesetting.
- SQLite OCR/translation cache.
- Workbench UI for image/text/PDF translation.
- CLI (`pageglyph serve`, `translate`, `ocr`, `pdf`, `doctor`, `config`).

## Impact

New code only. No existing Schnee repositories are touched. Apache-2.0.

## Acceptance

- [x] `POST /translate` returns `img` + `imgMap.boxes` for a Japanese fixture.
- [x] `withoutImage`, `type=html`, `callback` and CORS behave as specified.
- [x] `POST /translateRegion` returns `regionMap`.
- [x] OCR-only mode works without a translation model.
- [x] `pytest` covers the compatibility contract with a fake OCR/translator.
- [x] The workbench translates an uploaded image end to end.
- [x] No external network call in default mode.
