# pgv2-foundation-correctness — tasks

## Input identity

- [x] Add `DecodedImage.content_digest` (source bytes or decoded pixels).
- [x] Use it in `Pipeline.ocr_image` under the `ocr2` namespace.
- [x] Include backend identity, operator revision and preprocessing version in
  the OCR key (`ocr3`).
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

- [x] Add an ADR for content-addressed cache identity.
- [x] Add a regression assertion that changing `image.quality` misses the
  render cache.


## Added from advanced-ocr-and-layout proposal
- [ ] PaddleOCR-VL / RapidOCR / Manga OCR accuracy benchmark (ja/en/zh/ko)
- [ ] Bubble detection integration (evaluate KOMA, manga-image-translator)
- [ ] Vertical/horizontal/mixed text layout support
- [ ] Low-resolution and decorative text handling
