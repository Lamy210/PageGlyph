# Scanned PDF Translation

## Purpose

Translate scanned documents locally and return a readable translated PDF.

## Requirements

### Requirement: Safe rendering

The server SHALL render PDF pages with PDFium at a configurable DPI (default
180) without invoking Ghostscript, Poppler or PyMuPDF. It SHALL validate the DPI
range (36–600) and the rendered pixel count against `pdf.max_pixels` before
allocating the bitmap, serialise PDFium access across jobs, and render pages one
at a time instead of holding every full-resolution bitmap.

#### Scenario: encrypted or corrupt PDF

- **WHEN** a PDF cannot be opened
- **THEN** the API returns a 4xx JSON error
- **AND** no partial file remains in the cache.

#### Scenario: excessive render size

- **WHEN** a page would render above `pdf.max_pixels` or the DPI is outside the
  allowed range
- **THEN** the request fails before the bitmap is allocated.

### Requirement: Page limits

The server SHALL enforce `pdf.max_pages` and `pdf.max_side`, returning an error
before processing when the limit is exceeded.

#### Scenario: 300-page book

- **WHEN** the upload has 300 pages and the limit is 100
- **THEN** the request is rejected with an explanatory message.

### Requirement: Translated PDF output

Each page SHALL go through the same OCR/translation/typesetting pipeline and the
result SHALL be assembled into a PDF preserving page order and aspect ratio.

#### Scenario: 20-page manga chapter

- **WHEN** a 20-page scanned chapter is translated JA→EN
- **THEN** the response is a PDF with 20 pages
- **AND** headers report page and box counts.

#### Scenario: pages share an empty source buffer

- **WHEN** pages are rendered in memory and therefore have no source image bytes
- **THEN** each page is keyed by its decoded pixels
- **AND** no page returns another page's translated image.

### Requirement: Durable background jobs

Long PDFs SHALL be runnable as background jobs through
`POST /api/v1/translate/pdf/jobs`. A job SHALL expose status, progress, a
downloadable result and cancellation through `/api/v1/translate/pdf/jobs/{id}`,
`/result` and `DELETE`. Job metadata and results SHALL persist under the
PageGlyph home directory. An unfinished job found after a restart SHALL be
marked failed, never completed.

#### Scenario: resume after failure

- **WHEN** a job fails after some pages completed and is resumed
- **THEN** checkpointed pages are reused
- **AND** only unfinished pages are rendered and translated.

#### Scenario: browser disconnect

- **WHEN** the client closes the tab during a job
- **THEN** the job continues
- **AND** the result can be fetched by job ID.

#### Scenario: admission limit

- **WHEN** active plus queued jobs reach `pdf.job_max_active +
  pdf.job_max_queued`
- **THEN** a new job is rejected with 429 and `Retry-After`.

#### Scenario: delete a terminal job

- **WHEN** the client deletes a completed, failed or cancelled job
- **THEN** its metadata, source and result are removed.

#### Scenario: cancel a running job

- **WHEN** the client cancels a queued or running job
- **THEN** the cancellation signal is set
- **AND** the job ends as `cancelled`
- **AND** no result is served.

#### Scenario: restart after a crash

- **WHEN** the server starts and finds a job still marked running
- **THEN** that job is marked `failed` with an explicit restart reason.

#### Scenario: result not ready

- **WHEN** a result is requested before the job completes
- **THEN** the response is 409
- **AND** no partial PDF is returned.

#### Scenario: resume reuses checkpointed pages

- **WHEN** a failed job is resumed through `POST .../jobs/{id}/resume`
- **THEN** each completed page checkpointed under the job directory is reused
  without re-translating it
- **AND** only unfinished pages are rendered and translated.

#### Scenario: bounded store and retention

- **WHEN** the job store is operated
- **THEN** active and queued jobs are bounded
- **AND** a retention age is applied and a bounded number of recent jobs is kept.

#### Scenario: cancel races completion

- **WHEN** a cancel races with completion
- **THEN** the job ends as `cancelled`
- **AND** no result is published.

### Requirement: Digital text PDFs

The pipeline SHOULD extract embedded text for digital PDFs and skip OCR where
it is reliable; when it does so, rendered-page layout SHALL still be used
for typesetting.

#### Scenario: born-digital PDF

- **WHEN** a PDF contains selectable text
- **THEN** the extracted text is used as the OCR source
- **AND** OCR is not run on that page.
