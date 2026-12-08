# ADR 0005 — SQLite for local caching

- Status: Accepted
- Date: 2026-12-08

## Context

Repeated page refreshes and batch jobs re-run OCR and MT unnecessarily. The
cache must be local, zero-config, safe under concurrent requests, inspectable
and easy to delete.

## Decision

Use SQLite in WAL mode with three tables: `translations`, `ocr`, `images`.
Keys are SHA-256 digests over content and settings. Images are stored as BLOBs
with a size cap. The database lives under the platform data directory.

## Consequences

- No extra service; works offline and in tests.
- Concurrent readers are fine; writes are serialised by SQLite.
- A corrupted database can be deleted without affecting configuration.
- Rendering cache is added in P1; OCR/translation caching ships in P0.
- Users can disable caching entirely (`cache.enabled=false`).

## Update 2026-12-08 (0.1.6)

- Added per-table entry caps: `translate.cache_max_entries` (default 200,000)
  for translations, and optional `cache.max_image_entries` /
  `cache.max_ocr_entries`. The oldest rows are evicted after an insert so a
  long-running instance cannot fill the disk without bound.
