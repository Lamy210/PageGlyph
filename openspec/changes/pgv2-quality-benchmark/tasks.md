# pgv2-quality-benchmark — tasks

## Fixtures

- [x] Reuse the synthetic horizontal JA/EN, vertical JA and mixed-language
  fixtures with a fixed generator and document digests.
- [ ] Add low-resolution and dedicated two-column/ruby layout fixtures.
- [x] Split tuning and evaluation fixtures by source document in
  `fixtures/benchmark-manifest.json` (evaluation set starts empty and is
  documented as such).

## Measurement

- [x] Extend `scripts/benchmark.py` with the full condition record.
- [x] Record stage timings separately (OCR, translation, render).
- [ ] Record memory per stage; current report records process peak RSS only.
- [x] Distinguish cold and warm runs via an explicit cache mode.
- [x] Write raw per-item results and failures alongside aggregates.

## Gates

- [x] Add a deterministic model-free quality gate for CI.
- [x] Keep the local real-model scripts (`benchmark.py`, `eval_translation.py`)
  for recorded reports.
- [x] Record a dated baseline with the condition record.
- [ ] Add a release checklist item that rejects a claimed improvement without a
  recorded condition.
- [x] Document how to add fixtures without copyrighted content.

## Verification

- [x] Run the benchmark and commit the dated baseline.
- [x] Existing pytest and extension tests pass.
