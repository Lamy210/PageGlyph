# JaWildText evaluation (90 images) — 2026-12-10

Source: `llm-jp/jawildtext` (Apache-2.0) via the HF datasets server, 30 images
per subset (board_vqa signs, handwriting_ocr, receipt_kie), converted by
`scripts/dataset_adapter.py` with polygons scaled to the resized files.
Hybrid OCR, detection recall by center-in-polygon.

| Subset | Detection recall | CER | n |
|---|---:|---:|---:|
| board_vqa | 0.660 | 0.595 | 30 |
| handwriting_ocr | 0.979 | 0.253 | 30 |
| receipt_kie | 0.894 | 0.275 | 30 |
| **Overall** | **0.844** | 0.374 | 90 |

Receipt field accuracy (total/company) 0.32 over 60 considered fields:
Japanese store names without corporate suffixes are not extracted by the
current hints — recorded as a known gap, not tuned on this eval set.
Board VQA scenes are dense distant signage; many GT texts are tiny in frame.
Full rows: `2026-12-10-jawildtext-eval.json`. Images are gitignored under
`fixtures/datasets/jawildtext/` and regenerable from the adapter.
