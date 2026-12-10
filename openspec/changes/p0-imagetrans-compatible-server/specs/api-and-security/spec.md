## MODIFIED Requirements

### Requirement: OpenAI-compatible endpoints

The server SHALL implement `GET /v1/models`, `POST /v1/chat/completions`
(non-streaming and SSE), `POST /v1/translate` and `POST /v1/ocr`.

#### Scenario: ImageTrans ChatGPT plugin

- **WHEN** ImageTrans desktop is configured with host
  `http://127.0.0.1:51042/v1`
- **THEN** its translation prompts receive a valid assistant message.

#### Scenario: streaming client

- **WHEN** `stream: true` is requested
- **THEN** the server returns `text/event-stream` chunks and `[DONE]`.
