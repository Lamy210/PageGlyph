# pgv2-foundation-correctness — design

## Content identity

Add a cached `content_digest` property to `DecodedImage`:

- `raw` present: SHA-256 of `b"raw\0" + raw`.
- `raw` empty: SHA-256 of `b"pixels\0" + width + "x" + height + ":" + mode +
  b"\0" + image.tobytes()`.

The digest is the only identity input for OCR and render cache keys. `raw` stays
for payload handling but is no longer used directly as a key.

## Key layout

```
ocr2     = digest("ocr2", content_digest, engine, languages,
                  ocr.max_side, ocr.min_score, ocr.rapidocr_lang)
render2  = digest("render2", __version__, content_digest, source, target,
                  translator.name, translator.model, template,
                  digest("context", context_note), glossary_variant,
                  image settings, ocr settings)
```

The `2` suffix forces a clean namespace. Old rows stay readable by nothing and
are removed by the configured caps or TTL; no destructive migration is needed.

## OCR model identity

`OcrEngine.cache_identity` reports a stable revision without loading the model:

- RapidOCR: package version, `lang`, and the SHA-256 of an explicitly configured
  detector/recogniser file.
- Vision: the macOS version that ships the recogniser.
- Tesseract: resolved binary path, size and modification time.
- Hybrid: routing version plus both children.

`ocr.model_revision` is an operator override for custom or remote backends, and
`OCR_PREPROCESS_VERSION` is bumped whenever tiling or filtering changes OCR
output. All three enter the `ocr3` key, so replacing weights or preprocessing
cannot reuse lines from the previous model.

## Why pixels for PDF pages

Rendered PDF pages have no source image bytes. Hashing decoded pixels is the
only available identity. The PDF path already normalises to RGB and a bounded
side, so `tobytes()` is deterministic for a given page and DPI.

## Translation batch contract

`parse_json_translations` must return exactly `expected` items or raise. Remove
the `parsed[:expected]` truncation; an over-long response is a provider defect,
not something to hide. `Translator.translate` keeps its final count check.
`Pipeline.translate_texts` writes to the cache only after a successful batch, so
a rejected batch leaves no partial state.

A single-segment fallback may retry per segment, but the fallback must be
recorded in the result (usage/flag) rather than silently replacing text.

## Risks

- Pixel hashing costs one pass over the page. For a 2000x3000 RGB page this is a
  few milliseconds, negligible against OCR and translation, and computed once
  per `DecodedImage` instance.
- Pixel identity includes size and mode, so the same visual content in a
  different mode is treated as a different input. That is conservative.
- Old cache rows are not deleted eagerly; existing caps/TTL cover them.
