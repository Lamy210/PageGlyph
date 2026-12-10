# JaWildText subset evaluation (2026-12-10)

Source: `llm-jp/jawildtext` (Apache-2.0) via the HF datasets server:
6 board_vqa (signs), 6 handwriting_ocr, 6 receipt_kie images, converted by
`scripts/dataset_adapter.py` (polygons scaled to the resized files).
Hybrid OCR, detection recall by center-in-polygon.

| Subset | Detection recall | CER |
|---|---:|---:|
| board_vqa | 0.846 | 0.468 |
| handwriting_ocr | 0.976 | 0.086 |
| receipt_kie | 0.861 | 0.258 |

Overall detection recall 0.895. Receipt field accuracy (total/company)
0.25 — Japanese store names without corporate suffixes are not extracted by
the current hints; recorded as a known gap, not tuned against this eval set.

Full rows: `2026-12-10-jawildtext-eval.json`. Images are gitignored under
`fixtures/datasets/jawildtext/` and regenerable from the adapter.
