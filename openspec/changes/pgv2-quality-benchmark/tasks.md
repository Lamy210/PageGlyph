# pgv2-quality-benchmark — tasks

## Fixtures

- [ ] Generate synthetic horizontal JA/EN, vertical JA, mixed and low-resolution
  fixtures with a fixed seed.
- [ ] Add layout fixtures (two columns, panels, ruby-like annotations).
- [ ] Split tuning and evaluation fixtures by source document.

## Measurement

- [ ] Extend `scripts/benchmark.py` with the full condition record.
- [ ] Record stage timings and memory per stage.
- [ ] Distinguish cold, warm, partial-cache and full-cache runs.
- [ ] Write raw per-item results alongside aggregates.

## Gates

- [ ] Add a deterministic OCR/render golden test for CI.
- [ ] Add a local real-model quality script with a recorded report.
- [ ] Fail the release checklist when a claimed improvement has no record.
- [ ] Document how to add fixtures without copyrighted content.

## Verification

- [ ] Run the benchmark and commit a dated baseline.
- [ ] Existing pytest and extension tests pass.
