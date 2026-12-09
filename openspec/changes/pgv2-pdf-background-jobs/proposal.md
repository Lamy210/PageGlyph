# pgv2-pdf-background-jobs — durable PDF translation jobs

## Why

A long scanned PDF can outlive the browser tab that started it. The synchronous
endpoint has no status, no cancellation and no way to fetch a result later. The
Core v2 proposal lists PDF progress/jobs as P2, and the gap is now the largest
operational weakness in the PDF path.

## What changes

- Add `POST /api/v1/translate/pdf/jobs` returning 202 with a job ID.
- Add status, list, result download and cancellation endpoints.
- Store metadata, source and result under `<home>/jobs/pdf/<id>/`.
- Mark unfinished jobs failed after a restart; never report partial work as
  complete.
- Keep a bounded history of recent jobs.
- Run the job with the existing cancellation event and stage scheduler.

## Non-goals

- Resuming a partially translated document mid-file.
- A distributed queue or separate worker process.
- Keeping every historical job forever.

## Impact

No change to the synchronous endpoint. The new endpoints use the compatibility
auth scope. Disk usage grows with recent jobs and is bounded by the history
limit.

## Acceptance

- [x] A one-page PDF completes and returns a valid PDF.
- [x] Cancelling a running job ends as `cancelled`; no result is served.
- [x] Requesting a result before completion returns 409.
- [x] A startup finds a running job and marks it failed with a reason.
- [x] Non-PDF uploads are rejected.
