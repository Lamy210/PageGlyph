# pgv2-job-orchestration — tasks

## Scheduler

- [x] Add `JobScheduler` with bounded stage limits and a bounded waiter queue.
- [x] Wire OCR, translation and render acquisition/release through it.
- [x] Add `jobs.*` settings with 8 GB-safe defaults.
- [x] Return 429 for a full waiter queue and 503 with `Retry-After` for a queue
  timeout.

## Cancellation and state

- [x] Propagate disconnect and timeout into one cancellation event.
- [x] Check cancellation while queued and between pipeline stages.
- [x] Discard late results from cancelled requests. A stage that already
  completed may still populate the cache; the cancelled request does not apply
  its result.
- [x] Keep requests immutable: no server-side stale revision can overwrite a
  newer request. A durable per-job state machine remains future work.
- [x] Expose stage counts on `/api/v1/status`.

## Observability

- [x] Metrics: active, queued, completed, cancelled and rejected per stage.
- [ ] Log job ID, stage and terminal state without document content.

## Verification

- [x] Unit tests for admission, saturation, queue timeout and cancel.
- [x] API tests for 429/499 mapping.
- [x] Disconnect/timeout helper tests.
- [x] Existing API contract tests pass under default limits.
