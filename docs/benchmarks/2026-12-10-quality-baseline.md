# Quality baseline — Apple M4, 24 GB (2026-12-10)

This is the first report with the full condition record. It is a baseline for
future comparisons, not a quality claim about any particular engine.

## Condition

| | |
|---|---|
| Git revision | `94529de` |
| PageGlyph | 0.1.23 |
| Host | Apple M4, 24 GB, macOS 26.5.2, Python 3.12 |
| OCR | Hybrid (Vision `26.5.2` + RapidOCR 3.10.0, PP-OCRv6 small) |
| MT | `hf.co/tencent/Hy-MT3-1.8B-GGUF:Q4_K_M` via Ollama |
| Model digest | `7a7d65a16b38…` |
| Cache | disabled (`cold`) |
| Warm-up / repeats | 1 / 1 |
| Fixtures | `manga-ja.png`, `screenshot-mixed.png`, `vertical-ja.png` (SHA-256 in the JSON) |

## Results

| Stage | p50 | p95 |
|---|---:|---:|
| OCR | 861 ms | 1,429 ms |
| Translation | 6,531 ms | 6,979 ms |
| Rendering | 482 ms | 638 ms |
| End to end | 7,878 ms | 9,055 ms |

Per page:

| Fixture | End to end | OCR | Translation | Render |
|---|---:|---:|---:|---:|
| `manga-ja.png` | 9,055 ms | 1,429 ms | 6,979 ms | 638 ms |
| `screenshot-mixed.png` | 7,878 ms | 861 ms | 6,531 ms | 482 ms |
| `vertical-ja.png` | 4,730 ms | 375 ms | 4,126 ms | 223 ms |

Three requests, zero failures. Peak Python RSS was recorded in the JSON; it
excludes the Ollama process.

## Notes

- These numbers are slower than the 2026-12-08 cold record (P50 3.64 s). The
  older record does not contain a git SHA, model digest or stage breakdown, so
  the two cannot be compared directly. Treat this report as the start of the
  comparable series.
- Do not compare p50/p95 across machines or model revisions.
- CI runs `scripts/quality_gate.py`, a deterministic model-free check. It is a
  regression gate, not an OCR quality measurement.
- All fixtures are synthetic tuning data. Held-out evaluation documents belong
  in `fixtures/eval/` and must not overlap the tuning list in
  `fixtures/benchmark-manifest.json`.
