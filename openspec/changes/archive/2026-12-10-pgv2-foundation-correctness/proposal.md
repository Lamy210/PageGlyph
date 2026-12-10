# pgv2-foundation-correctness — input identity, cache correctness, translation contract

## Why

Reviewing v0.1.22 against the Core v2 proposal reproduced a correctness bug:
PDF pages are translated through `DecodedImage(raw=b"")`, and both the OCR and
rendered-image cache keys hash only `raw`. Different pages therefore share one
entry. A two-page reproduction returned page 1's translated image for page 2.

The same key gap lets OCR results cross pages and documents whenever settings
match. The caching spec says OCR is keyed by identical image bytes, so the
implementation and the spec disagree (ISSUE-021).

The batch translation parser also truncates an over-long model response with
`parsed[:expected]`, silently accepting extra segments. That violates the
segment-correspondence contract.

## What changes

- Add a content digest to `DecodedImage`: source bytes when present, decoded
  pixels otherwise.
- Key OCR and rendered-image cache entries by that digest, and bump their key
  namespace so entries written under the old scheme are never reused.
- Record the OCR model/runtime identity, an operator-managed revision and the
  preprocessing version in the OCR key.
- Reject over-long and under-long translation batches; never truncate or pad.
  Keep per-segment retry/fallback explicit and observable.
- Never cache a translation batch that failed validation.
- Update the `caching-and-performance`, `pdf-translation` and
  `image-translation` specs where they describe cache identity or segment
  correspondence.
- Add regression tests for both defects.

## Non-goals

- Changing the public API, cache tables, or provider interfaces.
- A full model registry, download manager and licence catalogue; those stay in
  the model/runtime lane.
- Reworking grouping, reading order or rendering.

## Already satisfied and corrected

`output_format` and `quality` are part of `ImageSettings`, which is already
serialised into the render key. Review found one gap: the per-request
`output_format` override is used for encoding but was absent from the key, so a
PNG request could receive a cached JPEG. The override is now part of the key and
covered by a regression test.

## Impact

Cache keys change. Old rendered/OCR rows become unreachable and age out through
the existing caps and TTL. No API or config change. Rollback means restoring
the previous key namespace version.

## Acceptance

- [x] Two different `DecodedImage`s with `raw=b""` never share OCR or render
  cache entries; the second reports `cached=false`.
- [x] A two-page PDF never returns page 1's image for page 2.
- [x] A model response with more or fewer segments than requested raises, and
  no pair from that batch is cached.
- [x] Changing the OCR backend identity, an explicit model file, the operator
  revision or the preprocessing version misses the OCR cache.
- [x] The existing suite passes and fixtures contain only synthetic content.

Verified before archive by `pytest -m "not integration"` (251 passed) and the
regression tests in `server/tests/test_pipeline.py`, `test_parsing.py` and
`test_ocr_identity.py`.
