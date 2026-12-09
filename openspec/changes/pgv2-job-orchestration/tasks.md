# pgv2-job-orchestration — tasks

## Scheduler

- [ ] Add `JobScheduler` with bounded queue and stage limits.
- [ ] Wire OCR, translation and render acquisition/release through it.
- [ ] Add `jobs.*` settings with 8 GB-safe defaults.
- [ ] Return 429/503 with `Retry-After` when saturated.

## Cancellation and state

- [ ] Propagate disconnect, client cancel and timeout into one token.
- [ ] Add the job state machine and expose states in the monitor.
- [ ] Discard late results from cancelled or superseded attempts.
- [ ] Track attempt ID and input revision per job.

## Observability

- [ ] Metrics: queue depth, wait time, active jobs, cancellations.
- [ ] Log job ID, stage and terminal state without document content.

## Verification

- [ ] Unit tests for admission, saturation, cancel and stale revision.
- [ ] Load test with the fake OCR/translator only.
- [ ] Existing API contract tests pass under default limits.
