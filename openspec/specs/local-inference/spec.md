# Local Inference

## Purpose

Provide offline OCR and translation on Apple Silicon and x86/ARM Linux, with
optional accelerators and no dependency on restricted cloud APIs.

## Requirements

### Requirement: OCR backend selection

The server SHALL support `rapidocr`, `vision`, `tesseract` and `auto`.
`auto` SHALL prefer RapidOCR, then Apple Vision, then Tesseract, and SHALL fail
with actionable installation guidance when none is available.

#### Scenario: macOS without RapidOCR

- **WHEN** `rapidocr`/`onnxruntime` are absent on macOS
- **THEN** `auto` selects Vision
- **AND** horizontal JA/EN images are still translated offline.

#### Scenario: vertical manga on macOS

- **WHEN** the source is vertical Japanese
- **THEN** RapidOCR (PP-OCRv6) is used rather than Vision.

### Requirement: Translation backends

The server SHALL support `mlx` (in-process, Apple Silicon), `ollama`
(HTTP), `openai`/OpenAI-compatible (LM Studio, llama.cpp, vLLM), and `none`
(OCR-only). `auto` SHALL use an explicit base URL first, then a running Ollama,
then in-process MLX.

#### Scenario: no backend configured

- **WHEN** no local model and no server are running
- **THEN** the API returns a clear error naming the install/pull command
- **AND** the server still serves OCR and health endpoints.

#### Scenario: model switch

- **WHEN** the user changes `translate.model`
- **THEN** a new backend is constructed without restarting the server.

### Requirement: Apple Silicon efficiency

MLX models SHALL be loaded lazily, reused, and serialised behind a lock. The
default configuration SHALL fit in 8 GB of unified memory at 4-bit
quantisation.

#### Scenario: repeated requests

- **WHEN** ten images are translated consecutively
- **THEN** the model is loaded once
- **AND** peak memory is reported by the benchmark script.

### Requirement: Model registry

The server SHALL expose a model catalogue at `GET /api/v1/models` with alias,
name, licence, size, backend, revision, languages, precision, quality profile
and status (`approved`, `experimental`, `gated`). Restricted models SHALL be
marked `gated`, SHALL NOT be installed automatically, and SHALL require an
explicit opt-in to install.

#### Scenario: gated model

- **WHEN** the catalogue contains a model with non-Apache-2.0 weights
- **THEN** its status is `gated`
- **AND** the CLI warns before installing it
- **AND** automatic first-run setup does not select it.

#### Scenario: model identity

- **WHEN** a benchmark or cache decision needs the model revision
- **THEN** the catalogue exposes a revision string or an empty value when the
  upstream does not provide a stable one.

#### Scenario: MLX install is atomic and validated

- **WHEN** an MLX model is installed
- **THEN** the pre-quantised model repository is downloaded atomically
- **AND** weights and tokenizer are validated before success is reported.

#### Scenario: partial or non-model directory is not installed

- **WHEN** an install leaves a partial directory, or a non-model directory
  such as the WebLLM bundle is present
- **THEN** it SHALL NOT be reported as installed or recommended.

### Requirement: Model licensing

The default downloadable model SHALL have an Apache-2.0-compatible weight
licence. Restricted models (Gemma Terms, CC-BY-NC, Tencent Community) SHALL be
opt-in and documented.
#### Scenario: first run

- **WHEN** the user runs the default MLX backend
- **THEN** only an Apache-2.0 model is downloaded automatically.

### Requirement: Prompt contract

Batch prompts SHALL instruct the model to return a JSON array with exactly the
same number of segments and SHALL include target language, optional context and
glossary terms.

#### Scenario: glossary

- **WHEN** a glossary contains `魔王 => Demon Lord`
- **THEN** the prompt includes that mapping
- **AND** cached results are keyed by the glossary-independent source text only
  when semantics are unchanged; changing the glossary invalidates new lookups.
