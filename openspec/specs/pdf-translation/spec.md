# Scanned PDF Translation

## Purpose

Translate scanned documents locally and return a readable translated PDF.

## Requirements

### Requirement: Safe rendering

The server SHALL render PDF pages with PDFium at a configurable DPI (default
180) without invoking Ghostscript, Poppler or PyMuPDF.

#### Scenario: encrypted or corrupt PDF

- **WHEN** a PDF cannot be opened
- **THEN** the API returns a 4xx JSON error
- **AND** no partial file remains in the cache.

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

### Requirement: Progress and jobs (P1)

Long PDFs SHALL be runnable as background jobs with status, progress and a
downloadable result.

#### Scenario: browser disconnect

- **WHEN** the client closes the tab during a job
- **THEN** the job continues
- **AND** the result can be fetched by job ID.

### Requirement: Digital text PDFs

The pipeline SHOULD extract embedded text for digital PDFs and skip OCR where
it is reliable, while still using rendered-page layout for typesetting.

#### Scenario: born-digital PDF

- **WHEN** a PDF contains selectable text
- **THEN** the extracted text is used as the OCR source
- **AND** OCR is not run on that page.
