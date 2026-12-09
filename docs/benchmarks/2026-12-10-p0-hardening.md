# P0 hardening benchmark — Apple M4, 24 GB (2026-12-10)

Condition record for the P0 hardening branch. This is **not** a before/after
performance claim: the fixture set grew from three to six images and this run
uses one repeat with one warm-up. Compare only within the same condition.

## Condition

| | |
|---|---|
| Git revision | `32158e2` (`fix/p0-hardening`) |
| PageGlyph | 0.1.25 + P0 hardening |
| Host | Apple M4, 24 GB, macOS 26.5.2, Python 3.12 |
| OCR | Hybrid (Vision + RapidOCR 3.10.0) |
| MT | `hf.co/tencent/Hy-MT3-1.8B-GGUF:Q4_K_M` via Ollama |
| Cache | disabled (`cold`) |
| Warm-up / repeats | 1 / 1 |
| Fixtures | six synthetic tuning images (digests in the JSON) |

## Results

| Stage | p50 | p95 |
|---|---:|---:|
| OCR | 383 ms | 889 ms |
| Translation | 4,960 ms | 5,975 ms |
| Rendering | 220 ms | 504 ms |
| End to end | 5,919 ms | 6,915 ms |

Per page:

| Fixture | End to end | OCR | Translation | Render |
|---|---:|---:|---:|---:|
| `manga-ja.png` | 6,915 ms | 889 ms | 5,420 ms | 504 ms |
| `manga-ja-lowres.png` | 6,184 ms | 683 ms | 5,163 ms | 255 ms |
| `screenshot-mixed.png` | 5,654 ms | 396 ms | 4,758 ms | 411 ms |
| `two-column-ja.png` | 6,568 ms | 371 ms | 5,975 ms | 141 ms |
| `ruby-ja.png` | 4,527 ms | 266 ms | 3,987 ms | 184 ms |
| `vertical-ja.png` | 4,082 ms | 289 ms | 3,545 ms | 160 ms |

Six requests, zero failures. Peak Python RSS 600 MB; per-stage RSS deltas are in
the JSON.

## Notes

- The previous comparable baseline (`2026-12-10-quality-baseline.md`) used three
  fixtures and a different revision. Do not present this run as a speed-up.
- Translation still dominates (~84% of end-to-end time).
- Per-stage RSS deltas are boundary measurements, not allocation attribution.
- CI runs the deterministic model-free gate; this report is a local real-model
  measurement.
