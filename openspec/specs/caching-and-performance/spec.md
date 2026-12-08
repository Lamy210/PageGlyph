# Caching, Batching and Performance

## Purpose

Make repeated and batch translation fast without hiding correctness problems.

## Requirements

### Requirement: Text cache

The server SHALL cache translations in a local SQLite database keyed by engine,
model, source language, target language, glossary version and source text.

#### Scenario: repeat request

- **WHEN** the same text is translated twice with the same settings
- **THEN** the second request does not call the model
- **AND** reports `cached: true` on the native API.

### Requirement: OCR cache

The server SHALL cache OCR lines for identical image bytes and OCR settings.

#### Scenario: re-render with a different target language

- **WHEN** only the target language changes
- **THEN** OCR is reused
- **AND** only translation and rendering run.

### Requirement: Rendered-image cache

The server SHALL cache rendered pages keyed by image hash, OCR settings,
translation settings and target text.

#### Scenario: extension refresh

- **WHEN** a page image is translated again after a browser refresh
- **THEN** the rendered bytes are returned without OCR or inference.

### Requirement: Batch and parallel processing

The server SHALL translate multiple images in one request, process PDF pages
with bounded parallelism, and never exceed the configured model concurrency.

#### Scenario: 20-page PDF

- **WHEN** a 20-page PDF is submitted
- **THEN** PDF pages are rendered sequentially because PDFium objects are not
  safe to share across threads
- **AND** translation calls remain serialised for MLX while HTTP backends may
  process independent requests concurrently.
- **AND** process-based page parallelism is a future optimisation, not a
  documented guarantee.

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

### Requirement: Backpressure

Image uploads SHALL be bounded by `server.max_upload_mb`; jobs SHALL be limited
to a small queue and return HTTP 429 or 503 when saturated.

#### Scenario: oversized upload

- **WHEN** an image exceeds the limit
- **THEN** the request is rejected before decoding.
