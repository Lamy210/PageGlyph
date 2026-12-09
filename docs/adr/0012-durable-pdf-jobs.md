# ADR 0012 — Durable PDF background jobs

- Status: Accepted
- Date: 2026-12-10

## Context

The synchronous `/api/v1/translate/pdf` request keeps a large upload, a page
loop and the result in one HTTP connection. A long document can outlive a
browser tab, and a cancelled request has no way to fetch a partial result.

## Decision

Add `POST /api/v1/translate/pdf/jobs` with a filesystem-backed store under
`<home>/jobs/pdf/<job-id>/`:

- `meta.json` is written atomically and records state, progress, errors and
  counts.
- `source.pdf` keeps the input for audit and future resume work.
- `result.pdf` exists only for a completed job.

A daemon thread runs `translate_pdf` with the existing cancellation event. PDFium
access is serialised by a module lock; DPI and rendered pixel counts are checked
before allocation; pages are rendered one at a time. The job states are `queued`,
`running`, `cancelling`, `completed`, `failed` and `cancelled`. Active and queued
jobs are bounded by `pdf.job_max_active` / `pdf.job_max_queued`; the store keeps
a bounded number of recent jobs and applies `pdf.job_ttl_days`. A terminal job
can be deleted. On startup, any non-terminal job becomes `failed` with an
explicit "server restarted" reason.

## Consequences

- A browser disconnect no longer loses the job; the client can poll by ID.
- A cancel that races with completion deletes the late result and reports
  `cancelled`, so a cancelled job never publishes output.
- Results survive a restart; unfinished work does not pretend to succeed.
- This is a single-process store: no distributed queue, and a killed process
  cannot resume mid-document.
- Job IDs are random; the endpoints use the same compatibility auth as PDF
  translation. No new public exposure is added.

## Alternatives

- A SQLite job table: useful later, but files keep large results out of the
  cache database and are easier to inspect.
- A separate worker process: more robust for uncancellable native calls, but a
  larger operational change than this slice.
