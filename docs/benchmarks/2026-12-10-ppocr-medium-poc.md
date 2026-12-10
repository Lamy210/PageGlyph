# PP-OCRv6 Medium PoC — Apple M4 (2026-12-10)

Medium det/rec ONNX from the RapidOCR registry (ModelScope v3.10.0), SHA-256
verified against the registry pins:
det `92078b73…`, rec `eef44482…` (~132 MiB total). Evaluated via explicit
`ocr.rapidocr_det_model`/`rec_model` paths on the 24-image tuning corpus,
grouped CER, RapidOCR-only for both arms:

| Model | Mean CER | Manga | Screenshot | Two-column | Vertical |
|---|---:|---:|---:|---:|---:|
| Small (bundled) | 0.0253 | 0.0536 | 0.000 | 0.000 | 0.0477 |
| Medium | 0.0533 | 0.0462 | 0.000 | 0.000 | 0.1670 |

Medium is better on manga (0.046 vs 0.054) but much worse on synthetic
vertical columns (0.167 vs 0.048); overall mean CER is worse and the model
is ~6x larger. **Not adopted.** Timing per image was in the same noisy range
(single-run variance dominates), so no speed claim is made either way.
