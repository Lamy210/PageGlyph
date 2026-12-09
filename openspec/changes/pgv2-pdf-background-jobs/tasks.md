# pgv2-pdf-background-jobs — tasks

- [x] Filesystem job store with atomic metadata writes.
- [x] Background worker using `translate_pdf` and the cancellation event.
- [x] Create, list, status, result and cancel endpoints.
- [x] Completed/failed/cancelled states and bounded retention.
- [x] Restart recovery marks unfinished jobs failed.
- [x] Tests for completion, cancellation, restart and non-PDF input.
- [ ] Resume a partially translated document after restart.
- [ ] Surface jobs in the workbench UI.
