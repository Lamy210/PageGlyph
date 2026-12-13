## MODIFIED Requirements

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
