# ADR 0011 — Content-addressed cache identity

- Status: Accepted
- Date: 2026-12-10

## Context

Rendered PDF pages are created in memory and have no source image bytes. Both
the OCR and rendered-image cache keys hashed only `DecodedImage.raw`, which is
empty for these pages, so every page with the same settings shared one entry.
A two-page reproduction returned page 1's translated image for page 2.

The same key also missed the per-request output format, so a PNG request could
receive a cached JPEG.

## Decision

`DecodedImage.content_digest` is the input identity:

- source bytes when present, otherwise
- SHA-256 of width, height, mode, palette/transparency metadata and decoded
  pixels.

OCR keys include the digest, backend identity (`OcrEngine.cache_identity`), an
operator-managed `ocr.model_revision`, and `OCR_PREPROCESS_VERSION`. Render keys
include the digest, translation settings, effective output format and renderer
version. Translation keys include `translate.model_revision`, temperature,
batch/strategy settings, glossary and context. Namespaces were bumped (`ocr3`,
`render2`) so old entries are never reused.

Pixel hashing is computed once per `DecodedImage` and only when a cache read or
write can happen.

## Consequences

- Different pages and different in-memory frames cannot share OCR or render
  entries.
- Replacing model weights or preprocessing invalidates OCR when the backend can
  report a revision; a custom backend can set `ocr.model_revision`.
- Old cache rows become unreachable and age out through the existing caps/TTL.
- A transport that provides no model identity still relies on its backend name
  and the operator revision; the full model registry remains separate work.
