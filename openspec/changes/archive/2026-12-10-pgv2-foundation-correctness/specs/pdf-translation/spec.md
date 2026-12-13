## MODIFIED Requirements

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
