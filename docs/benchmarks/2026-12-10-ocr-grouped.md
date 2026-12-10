# OCR grouped evaluation — 2026-12-10

## Correction to the previous record

The 2026-12-10 region baseline (`2026-12-10-ocr-regions.json`, CER mean 0.256)
was inflated by two evaluation bugs, not OCR quality:

1. The vertical fixture's reference text was ordered by drawing order
   (left column first) instead of Japanese reading order (right column first).
   Raw RapidOCR output was already perfect and correctly ordered.
2. CER concatenated raw engine lines, whose global sort interleaves columns;
   the pipeline's grouping stage exists precisely to fix that order.

## Corrected measurement

`scripts/eval_ocr.py` now scores grouped reading order by default
(`--no-group` keeps the raw-line mode). Hybrid OCR on the synthetic fixtures:

| Image | CER | Detection recall | Precision | Reading order |
|---|---:|---:|---:|---:|
| manga-ja.png | 0.025 | 1.0 | 1.0 | 1.0 |
| screenshot-mixed.png | 0.0166 | 1.0 | 1.0 | 1.0 |
| vertical-ja.png | 0.0 | 1.0 | 1.0 | 1.0 |

Remaining manga CER (2.5%) is recognition error (small kana, punctuation
merges), not ordering.

## Known limitation

Horizontal manga panel order follows the product spec (left-to-right columns).
Right-to-left panel ordering for Japanese manga requires panel hierarchy
detection and is future layout work; the manifest order follows the current
spec so the metric measures ordering regressions, not panel semantics.
