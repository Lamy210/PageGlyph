# Caching, Batching and Performance

## Purpose

Make repeated and batch translation fast without hiding correctness problems.

## Requirements

### Requirement: Text cache

The server SHALL cache translations in a local SQLite database keyed by engine,
model, source language, target language, model revision, decoding settings,
glossary version and source text.

#### Scenario: repeat request

- **WHEN** the same text is translated twice with the same settings
- **THEN** the second request does not call the model
- **AND** reports `cached: true` on the native API.

#### Scenario: model revision changes

- **WHEN** `translate.model_revision`, temperature, batch settings or the
  glossary change
- **THEN** previously cached translations are not reused.

### Requirement: OCR cache

The server SHALL cache OCR lines for identical input content, OCR settings, and
model/runtime revision. Input content is the source image bytes when they exist,
or a digest of the decoded pixels for in-memory pages such as rendered PDF
pages. The revision includes the backend identity, any operator-managed model
revision, the OCR preprocessing version, `line_reocr` and `vertical`.

#### Scenario: re-render with a different target language

- **WHEN** only the target language changes
- **THEN** OCR is reused
- **AND** only translation and rendering run.

#### Scenario: in-memory pages without source bytes

- **WHEN** two different pages are rendered in memory and have no source image
  bytes
- **THEN** their OCR results are cached separately
- **AND** one page never receives another page's OCR lines.

#### Scenario: OCR model or preprocessing replaced

- **WHEN** the backend revision, an explicit model file, the operator revision
  or the preprocessing version changes
- **THEN** OCR is recomputed
- **AND** lines produced by the previous model are not reused.

### Requirement: Rendered-image cache

The server SHALL cache rendered pages keyed by the input content digest (source
bytes or decoded pixels), OCR settings, translation settings, target text and
the effective output format.

#### Scenario: extension refresh

- **WHEN** a page image is translated again after a browser refresh
- **THEN** the rendered bytes are returned without OCR or inference.

#### Scenario: image caching disabled

- **WHEN** `cache.store_images=false`
- **THEN** no rendered image is read from or written to the cache.

#### Scenario: output format validation

- **WHEN** a native request asks for an unsupported output format
- **THEN** the response is 400 before rendering.

#### Scenario: two pages with no source bytes

- **WHEN** two different in-memory pages share the same settings
- **THEN** the second page is not served from the first page's cache entry.

### Requirement: Batch and parallel processing

The server SHALL translate multiple images in one request, process PDF pages
sequentially within a job, and never exceed the configured stage concurrency.

#### Scenario: 20-page PDF

- **WHEN** a 20-page PDF is submitted
- **THEN** pages are rendered and translated one at a time within that job
- **AND** PDFium access is serialised across concurrent jobs
- **AND** OCR, translation and rendering remain bounded by `jobs.*`.
- **AND** up to `pdf.job_max_active` PDF jobs may run concurrently, with excess
  jobs queued or rejected by the PDF job admission limit.

### Requirement: Cache capacity

Translation, OCR and rendered-image tables SHALL support an entry cap. When a
cap is set, the oldest rows SHALL be evicted after an insert so a long-running
instance cannot fill the disk without bound.

#### Scenario: configured cap reached

- **WHEN** the translation table exceeds `translate.cache_max_entries`
- **THEN** the oldest rows are deleted
- **AND** the newest rows remain readable.

### Requirement: Metrics

The server SHALL expose local Prometheus metrics for request count, latency,
errors and cache hits at `/metrics`, with no external reporting.

#### Scenario: benchmark

- **WHEN** `scripts/benchmark.py` runs
- **THEN** p50/p95 latency, pages/minute, peak RSS and cache hit rate are written
  to `docs/benchmarks/`.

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
