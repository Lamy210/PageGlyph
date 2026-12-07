# API and Security

## Purpose

Expose translation to clients without turning a local tool into an open proxy
or leaking private documents.

## Requirements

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

### Requirement: Authentication

Loopback requests SHALL work without a token. Non-loopback requests SHALL
require a bearer token or `X-PageGlyph-Token` when `server.api_token` is set.
Public binding without a token SHALL be refused at startup.

#### Scenario: LAN attacker

- **WHEN** a non-loopback client calls `/v1/translate` without the token
- **THEN** the response is 401
- **AND** no OCR or model work is performed.

### Requirement: Secret handling

API keys SHALL be read from environment or config, SHALL be redacted from
`/api/v1/config` and CLI output, and SHALL never be written to logs or cache.

#### Scenario: diagnostic dump

- **WHEN** `pageglyph config` prints settings
- **THEN** `api_key` and `api_token` show `***`.

### Requirement: Request logging

Access logs SHALL contain method, path, status and latency only; they SHALL NOT
contain source text, translated text, image bytes or tokens.

#### Scenario: verbose failure

- **WHEN** a translation provider fails
- **THEN** the log contains the provider error type/status
- **AND** not the full document text.

### Requirement: Outbound network policy

Default mode SHALL make no outbound connection. A non-loopback model host SHALL
require `translate.allow_external=true` or an explicit per-request ImageTrans
`apis` host.

#### Scenario: accidental cloud host

- **WHEN** `translate.base_url` points to a public host without opt-in
- **THEN** startup/request fails with a policy error.

### Requirement: Dependency and model licence policy

New runtime dependencies SHALL be Apache-2.0/MIT/BSD/OFL-compatible. AGPL/GPL
dependencies SHALL not be linked into the server; optional CLIs may be invoked
as separate processes with documentation.

#### Scenario: pull request

- **WHEN** a dependency is added
- **THEN** CI checks the allow-list
- **AND** `NOTICE` is updated when attribution is required.
