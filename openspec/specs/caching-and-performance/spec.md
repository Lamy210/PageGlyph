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
- **THEN** pages are rendered in parallel
- **AND** translation calls remain serialised for MLX while HTTP backends may
  process independent requests concurrently.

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
