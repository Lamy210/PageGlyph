## MODIFIED Requirements

### Requirement: Backpressure and bounded stage execution

Image uploads SHALL be bounded by `server.max_upload_mb`. OCR, translation and
rendering SHALL each run behind a configurable concurrency limit with a bounded
waiter queue (`jobs.*`). A request beyond the waiter limit SHALL receive HTTP
429; a request that waits longer than `jobs.queue_timeout_s` SHALL receive HTTP
503 with a `Retry-After` header.

#### Scenario: oversized upload

- **WHEN** an image exceeds the limit
- **THEN** the request is rejected before decoding.

#### Scenario: burst above the waiter limit

- **WHEN** more requests wait for a busy stage than `jobs.max_waiters`
- **THEN** the excess request receives 429
- **AND** the response includes `Retry-After`.

#### Scenario: queue timeout

- **WHEN** a request waits longer than `jobs.queue_timeout_s`
- **THEN** it receives 503
- **AND** it is not started after the client has gone.

#### Scenario: client disconnect

- **WHEN** the client disconnects during OCR, translation or rendering
- **THEN** the cancellation signal is set
- **AND** the next stage is not started
- **AND** the result is discarded.

#### Scenario: cancellation while queued

- **WHEN** the client disconnects or a request times out while queued, or a
  cancellation signal is set between stages
- **THEN** the cancellation signal is observed
- **AND** a late result from the cancelled request is discarded.

#### Scenario: stage counts observable

- **WHEN** an operator reads `/api/v1/status` or `/metrics`
- **THEN** stage counts (active, queued, completed, cancelled, rejected) are
  exposed.
