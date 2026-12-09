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

- Add a process-local scheduler with bounded concurrency for OCR, translation
  and rendering, plus a bounded waiter queue and `jobs.*` settings.
- Reject excess work with 429 (waiter limit) or 503 (queue timeout) and
  `Retry-After`; never grow the queue without bound.
- Propagate a cancellation signal from client disconnect and request timeout
  into the pipeline. It is checked while queued and between stages; late results
  are discarded and not cached.
- Expose per-stage active/queued/completed/cancelled/rejected counts on
  `/api/v1/status` and as Prometheus gauges on `/metrics`.
- Keep request-scoped jobs: a request's input is immutable, so a cancelled
  request cannot apply a stale result.

## Non-goals

- A distributed queue, Redis, or a separate worker service.
- A generic durable job service for every endpoint. PDF translation has its own
  durable store (ADR 0012); other endpoints remain request-scoped.
- Process isolation for native calls that cannot be cancelled (tracked later).
- Changing provider interfaces.

## Impact

New `jobs.*` settings. Default values keep current single-user behaviour on an
8 GB machine. Public APIs gain 429/503 responses on saturation; the browser
extension and ImageTrans integration should treat those as retryable and honour
`Retry-After`.

## Acceptance

- [x] A burst above the configured limit receives 429/503 instead of unbounded
  work.
- [x] Cancelling a request stops further stages at the next boundary and frees
  its slot.
- [x] Stage queue/running/completed/cancelled/rejected counts are observable on
  `/api/v1/status`.
- [x] Queue, active and rejection counts are exported on `/metrics`.
- [x] A cancelled request's late result is discarded.
- [x] Tests cover admission, waiter limits, queue timeout, cancellation while
  queued, API 429/499 mapping and the disconnect helper.
- [x] Default settings pass the existing suite.
