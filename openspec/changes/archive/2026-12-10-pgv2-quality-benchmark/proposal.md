# pgv2-quality-benchmark — reproducible baseline and quality gates

## Why

Recorded numbers mix different conditions: some are warm, some cold, some
include only the Python process, and the vertical-text CER includes reading-order
errors. CI can pass with fake OCR/translator even when real recognition quality
regresses. Without a separated baseline and dataset split, later P1/P2 changes
cannot be judged.

## What changes

- Define a deterministic, synthetic fixture set for detection, recognition,
  layout and rendering. No copyrighted pages and no page-specific URLs.
- Record stage metrics separately: detection, recognition, layout, translation,
  mask, render.
- Record the environment and run conditions with every result: git SHA, model
  revision/digest, OS, hardware, runtime version, threads, batch size, input
  size, cache state, warm-up count, repetitions, raw results and error count.
- Separate tuning fixtures from final evaluation fixtures at the document level.
- Add quality-gate scripts that can run in CI with fakes and locally with real
  models; a fake-only pass must not be reported as an OCR quality pass.
- Keep performance claims tied to recorded results under `docs/benchmarks/`.

## Non-goals

- Training or fine-tuning models.
- A 600-image licensed corpus in the first slice; start with a reproducible
  synthetic subset and grow it.
- Absolute M4 targets as CI gates on shared runners.

## Impact

New scripts and docs; CI gains a fast deterministic gate. Real-model evaluation
remains a local, recorded step until a dedicated runner exists.

## Acceptance

- [x] `scripts/benchmark.py` writes the full condition record.
- [x] Stage metrics are reported separately, not only as end-to-end totals.
- [x] A synthetic regression fixture fails when grouping, wrapping, masking,
  cache identity or the segment contract regresses.
- [x] Evaluation and tuning fixtures do not share source documents (manifest).
- [x] CI distinguishes model-free correctness from real-model quality.
- [x] `docs/benchmarks/` contains a dated baseline with the condition record.
