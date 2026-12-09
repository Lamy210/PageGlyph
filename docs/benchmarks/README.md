# Benchmark records

Every report produced by `scripts/benchmark.py` contains a `condition` block so
a number can be reproduced and compared instead of being an unexplained result.

## Condition record

| Field | Meaning |
|---|---|
| `git_sha` | Revision that produced the run |
| `pageglyph_version` | Package version |
| `platform`, `machine`, `python`, `cpu_count` | Host environment |
| `provider`, `model`, `model_digest`, `prompt_profile` | Translation identity |
| `ocr_engine`, `ocr_identity` | OCR backend and model/runtime revision |
| `cache_enabled`, `cache_mode` | Cache state (`cold`/`warm`) |
| `warmup`, `repeat` | Run counts before measurement |
| `images[]` | Name, size, byte length and SHA-256 per input |
| `runtime` | RapidOCR, ONNX Runtime, Pillow, NumPy, OpenCV, PDFium versions |

`stages` reports OCR, translation and render time separately, with p50/p95/mean/
max. `results` keeps every measured request and `failures` keeps errors instead
of hiding them.

## Reporting rules

- **Warm inference** means the model is loaded and the result cache is disabled
  or cleared. Record which one.
- Cold start, partial cache and full cache are separate runs with separate
  records.
- Do not compare p50/p95 across different machines or model revisions.
- A failed input stays in `failures`; it is not dropped from the record.
- Shared-runner CI uses `scripts/quality_gate.py`, which is deterministic and
  model-free. A passing CI gate is a regression check, not an OCR quality claim.

## Tuning and evaluation splits

`fixtures/benchmark-manifest.json` lists which files are tuning data and which
are held-out evaluation data. The current fixtures are all synthetic tuning
data; add independent documents under `fixtures/eval/` before claiming
generalisation. The quality gate fails if a document appears in both splits.

## Reproduce

```bash
python scripts/make_fixtures.py
python scripts/benchmark.py --images fixtures --repeat 3 --warmup 1 \
  --provider ollama --model <model> --no-cache \
  --out docs/benchmarks/<date>-<machine>-<model>.json
python scripts/quality_gate.py
```
