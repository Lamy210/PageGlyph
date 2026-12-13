# quality-benchmark Specification

## Purpose

Make performance and quality claims reproducible: every recorded result carries
its full run condition, stage metrics are reported separately, fixtures stay
synthetic and split into tuning and held-out sets, and CI separates model-free
correctness from real-model quality.

## Requirements
### Requirement: Reproducible benchmark record

`scripts/benchmark.py` SHALL write a full condition record with every result,
and benchmark results SHALL be recorded separately per stage (detection,
recognition, layout, translation, mask, render).

#### Scenario: condition record fields

- **WHEN** `scripts/benchmark.py` runs
- **THEN** the record includes git SHA, model revision/digest, OS, hardware,
  runtime version, threads, batch size, input size, cache state, warm-up
  count, repetitions, raw results and error count
- **AND** stage metrics are reported separately, not only as end-to-end totals.

#### Scenario: claims tied to recorded results

- **WHEN** a performance claim is made
- **THEN** it is tied to a recorded result under `docs/benchmarks/` with its
  condition record.

### Requirement: Fixture separation and quality gates

Fixtures SHALL be deterministic and synthetic, with no copyrighted pages and
no page-specific URLs. Tuning and evaluation fixtures SHALL be separated at
the document level. A fake-only pass SHALL NOT be reported as an OCR quality
pass.

#### Scenario: tuning and evaluation fixtures are separate

- **WHEN** the fixture manifest is inspected
- **THEN** evaluation and tuning fixtures do not share source documents.

#### Scenario: CI distinguishes fake-only correctness

- **WHEN** a quality gate runs in CI with fakes
- **THEN** model-free correctness is distinguished from real-model quality.

#### Scenario: synthetic regression fixture

- **WHEN** grouping, wrapping, masking, cache identity or the segment
  contract regresses
- **THEN** a synthetic regression fixture fails.

