# Image Translation Pipeline

## Purpose

Turn a raster image containing text into an image with readable translated
text, plus a structured map of the detected regions.

## Requirements

### Requirement: Image decoding

The pipeline SHALL accept PNG, JPEG, WebP, GIF, BMP and TIFF bytes, data URIs,
base64 strings and local paths, apply EXIF orientation, and reject images over
60 megapixels or 40 MB by default.

#### Scenario: EXIF-rotated phone photo

- **WHEN** a JPEG with orientation metadata is translated
- **THEN** boxes and the output use the displayed orientation.

### Requirement: OCR line detection

The pipeline SHALL detect text lines with polygons, confidence, and horizontal
or vertical direction using a local OCR backend.

#### Scenario: vertical Japanese column

- **WHEN** a tall CJK text box is recognised
- **THEN** it is marked `direction: vertical`
- **AND** reading order puts rightmost columns first.

### Requirement: Paragraph and bubble grouping

The pipeline SHALL group nearby OCR lines into translation units before
translation, using text-size-relative thresholds, and preserve member lines.

#### Scenario: two-line speech bubble

- **WHEN** two stacked lines overlap horizontally within half a line height
- **THEN** they form one group and one translation request
- **AND** the group geometry is the union of both lines.

#### Scenario: separate bubbles

- **WHEN** two groups are separated by more than 1.6 line heights
- **THEN** they remain separate translation units.

#### Scenario: multi-column page

- **WHEN** a page has a clear vertical gutter between two columns
- **THEN** groups are read one column at a time
- **AND** the columns run left-to-right for horizontal text and right-to-left for
  vertical CJK text.

#### Scenario: large page

- **WHEN** a page has thousands of OCR lines
- **THEN** grouping compares spatial neighbours rather than every pair
- **AND** produces the same groups as an all-pairs comparison.

### Requirement: Batch translation with context

Groups from one image SHALL be translated in one batch, in reading order, and
the model SHALL return the same number of segments. When
`translate.segment_ids` is enabled, structured providers SHALL receive stable
segment IDs and SHALL return the same IDs in the same order. Missing, duplicate,
unknown, reordered or empty segments SHALL be rejected and retried per segment,
never cached. The default positional contract SHALL validate count and
non-empty output.

#### Scenario: batch count mismatch

- **WHEN** a model returns the wrong number of segments
- **THEN** the pipeline retries each segment individually
- **AND** never silently shifts translations between boxes.
- **AND** an over-long response is never truncated to fit the request.

#### Scenario: segment ID mismatch

- **WHEN** a structured batch response has missing, duplicate, unknown or
  reordered IDs, or an empty translation
- **THEN** the batch is rejected
- **AND** each segment is retried individually
- **AND** no pair from the rejected batch is cached.

#### Scenario: segment-ID mode is opt-in

- **WHEN** `translate.segment_ids` is not enabled
- **THEN** the default positional contract is used
- **AND** segment-ID mode remains opt-in because it measurably costs output
  tokens on Hy-MT3.

### Requirement: Text removal

The pipeline SHALL remove source text before drawing, using flat-colour fill
for uniform bubbles and OpenCV inpainting for textured regions. The mask SHALL
target glyph pixels rather than the whole OCR box, SHALL drop a dominant
background component, and SHALL dilate in proportion to glyph height.

#### Scenario: white speech bubble

- **WHEN** the ring around a text group is nearly uniform
- **THEN** the text area is filled with the ring colour
- **AND** no blurred text ghost remains.

#### Scenario: text over screentone

- **WHEN** the OCR box contains a noisy or gradient background
- **THEN** the mask keeps compact glyph components and excludes the background
- **AND** the inpainter does not invent texture across the whole box.

### Requirement: Typesetting

The pipeline SHALL choose a font size that fits the target area, wrap Latin
text by words and CJK by characters with basic kinsoku rules, support vertical
CJK columns, choose a contrasting text colour, and clip to the canvas.

#### Scenario: longer translation than source

- **WHEN** English text is longer than the original Japanese box
- **THEN** the box grows into a uniform bubble interior first
- **AND** the font shrinks to the configured minimum only if it still does not fit
- **AND** no wrapped line is silently dropped.
- **AND** `targetGeometry` reports the box actually used.

#### Scenario: dark background

- **WHEN** the region luminance is low
- **THEN** text is drawn light with a dark outline for contrast.

### Requirement: Structured result

Every translation SHALL return the source/translated text, source geometry,
target geometry, direction, engine, model and elapsed milliseconds.

#### Scenario: API consumer

- **WHEN** a client reads `imgMap.boxes`
- **THEN** each entry has `text`, `target`, `geometry`, and may include
  `targetGeometry` and `direction`.
