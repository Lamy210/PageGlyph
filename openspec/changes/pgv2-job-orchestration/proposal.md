# pgv2-job-orchestration — bounded execution, cancellation, job state

## Why

The current server has no bounded execution queue. Uploads, OCR and translation
enter the thread pool without a shared limit, so a burst of requests competes for
the same CPU, accelerator and memory. There is no 429/503 backpressure path, no
job state machine, and cancellation is limited to a per-request event that the
pipeline checks between stages.

The proposal requires deterministic behaviour under load and explicit job
states, and forbids applying a stale revision's result after the input changed.

## What changes

- Add a process-local scheduler with bounded admission, a small queue and a
  configurable concurrency limit for OCR, translation and render stages.
- Reject or queue excess work with 429/503 and `Retry-After`; never grow
  unbounded.
- Introduce explicit job states: `QUEUED`, `RUNNING`, `CANCELLING`,
  `COMPLETED`, `PARTIAL`, `FAILED`, `CANCELLED`.
- Propagate a cancellation token from HTTP disconnect, client cancel and
  timeout. Late results from a cancelled attempt are discarded.
- Track an attempt ID and input revision; a result for an old revision must not
  overwrite current state.
- Record queue depth, wait time, active jobs and cancellations in metrics.

## Non-goals

- A distributed queue, Redis, or a separate worker service.
- Process isolation for native calls that cannot be cancelled (tracked later).
- Changing provider interfaces.

## Impact

New settings under `server`/`jobs`. Default values keep current single-user
behaviour on an 8 GB machine. Public APIs gain 429/503 responses on saturation,
which is compatible with existing clients; the browser extension and ImageTrans
integration must still treat 429/503 as retryable and honour `Retry-After`
before this change is enabled by default.

## Acceptance

- [ ] A burst above the configured limit receives 429/503 instead of unbounded
  work.
- [ ] Cancelling a request stops further stages at the next boundary and frees
  its slot.
- [ ] Job states are observable on `/api/v1/status`.
- [ ] A stale revision result is not applied.
- [ ] Queue depth and wait time are in `/metrics`.
- [ ] Default settings pass the existing suite and a new load test.
