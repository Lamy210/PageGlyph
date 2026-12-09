# pgv2-foundation-correctness — tasks

## Input identity

- [x] Add `DecodedImage.content_digest` (source bytes or decoded pixels).
- [x] Use it in `Pipeline.ocr_image` under the `ocr2` namespace.
- [x] Use it in `Pipeline.translate_image` under the `render2` namespace.

## Regression coverage

- [x] Different `raw=b""` images do not share the OCR cache.
- [x] Different `raw=b""` images do not share the rendered-image cache.
- [x] A PDF-style two-page flow returns distinct translated images.
- [x] A same-bytes image still hits the cache (no false miss).
- [x] Changing the per-request output format misses the render cache.

## Translation contract

- [x] Remove the over-long truncation in `parse_json_translations`.
- [x] Parser tests for too many and too few segments.
- [x] Pipeline test: an invalid batch is not written to the translation cache.
- [x] Keep the existing single-segment behaviour intact.

## Specification and verification

- [x] Update the caching spec (image identity, not just raw bytes).
- [x] Update the PDF spec with the multi-page cache scenario.
- [x] Update the image-translation spec with segment-correspondence wording.
- [x] Run pytest, ruff check, ruff format --check, licence check.

## Follow-ups (not in this slice)

- [ ] Add the OCR model/preprocessing fingerprint to the OCR key once the model
  registry exposes a stable revision. Until then, swapping model files without
  changing settings can reuse OCR from the previous model.
- [ ] Add an ADR for content-addressed cache identity.
- [ ] Add a regression assertion that changing `image.quality` misses the
  render cache.
