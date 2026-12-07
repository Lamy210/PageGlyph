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

### Requirement: Batch translation with context

Groups from one image SHALL be translated in one batch, in reading order, and
the model SHALL return the same number of segments.

#### Scenario: batch count mismatch

- **WHEN** a model returns the wrong number of segments
- **THEN** the pipeline retries each segment individually
- **AND** never silently shifts translations between boxes.

### Requirement: Text removal

The pipeline SHALL remove source text before drawing, using flat-colour fill
for uniform bubbles and OpenCV inpainting for textured regions.

#### Scenario: white speech bubble

- **WHEN** the ring around a text group is nearly uniform
- **THEN** the text area is filled with the ring colour
- **AND** no blurred text ghost remains.

### Requirement: Typesetting

The pipeline SHALL choose a font size that fits the target area, wrap Latin
text by words and CJK by characters with basic kinsoku rules, support vertical
CJK columns, choose a contrasting text colour, and clip to the canvas.

#### Scenario: longer translation than source

- **WHEN** English text is longer than the original Japanese box
- **THEN** the font shrinks down to the configured minimum
- **AND** text remains inside the expanded target rectangle.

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
