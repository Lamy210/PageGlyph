## ADDED Requirements

### Requirement: Manga bubble detection and classification

The server SHALL detect speech bubbles in manga/comic images and classify
detected text regions as serifu (dialogue), onoma (sound effects), or
narration, using a YOLO-style detector with ONNX runtime and OpenCV fallback.

#### Scenario: bubble detection with ONNX weights

- **WHEN** ONNX model weights are available
- **THEN** `BubbleDetector._detect_onnx` loads them and performs inference
- **AND** detected regions include bounding boxes and confidence scores.

#### Scenario: bubble detection without weights

- **WHEN** no model weights are present
- **THEN** the detector falls back to OpenCV-based contour detection
- **AND** processing continues without error.

#### Scenario: text classification

- **WHEN** a text region is detected inside a bubble
- **THEN** it is classified as serifu, onoma, or narration
- **AND** the classification informs downstream translation and typesetting.

### Requirement: Glossary and translation memory integration

The manga pipeline SHALL integrate a SQLite-backed glossary store and
translation memory, supporting character name tracking across pages and
chapters via a `series_id`, and TMX import/export.

#### Scenario: character name consistency

- **WHEN** a character name is registered for a series
- **THEN** subsequent translations of that series use the registered name
- **AND** character names outrank static CSV glossary entries.

#### Scenario: TMX export

- **WHEN** translation memory entries exist for a series
- **THEN** they can be exported as valid TMX using stdlib XML serialization
- **AND** re-imported without data loss.

### Requirement: Archive batch processing

The server SHALL process CBZ/ZIP archives and image folders as batch jobs,
extracting pages, translating them through the bounded pipeline, and
repacking results while preserving original filenames and enforcing safety
limits on entry count and total size.

#### Scenario: CBZ batch translation

- **WHEN** a CBZ archive is submitted
- **THEN** pages are extracted, translated, and repacked into a result archive
- **AND** entry count does not exceed 1000 and total size does not exceed 400 MB.

#### Scenario: path traversal rejection

- **WHEN** an archive contains entries with path traversal sequences
- **THEN** those entries are rejected
- **AND** the job reports the rejection without writing outside the work directory.

#### Scenario: side-by-side comparison

- **WHEN** a batch job completes
- **THEN** the API exposes endpoints to list pages and retrieve original vs translated images
- **AND** the web UI provides navigation between pages.
