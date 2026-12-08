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

Translation and OCR SHALL make no outbound connection in default mode. A
non-loopback model host SHALL require `translate.allow_external=true` or an
explicit per-request ImageTrans `apis` host. The user-initiated
`/api/v1/fetch-image` helper is a separate, guarded exception described below.

#### Scenario: accidental cloud host

- **WHEN** `translate.base_url` points to a public host without opt-in
- **THEN** startup/request fails with a policy error.

### Requirement: Remote image fetch

`POST /api/v1/fetch-image` SHALL fetch an image for the browser extension when
cross-origin CORS headers block a direct fetch. It SHALL accept only HTTP(S),
resolve the host and reject loopback, private, link-local, multicast, reserved
and unspecified addresses unless `server.allow_private_image_fetch` is enabled,
re-validate every redirect, cap the redirect count and response size, accept
only `image/*`, and never log the URL.

#### Scenario: private address

- **WHEN** a client submits `http://127.0.0.1/secret.png`
- **THEN** the response is 403
- **AND** no request is made to the address.

#### Scenario: oversize image

- **WHEN** the remote image exceeds `server.max_upload_mb`
- **THEN** the response is 413
- **AND** the partial body is discarded.

### Requirement: Dependency and model licence policy

New runtime dependencies SHALL be Apache-2.0/MIT/BSD/OFL-compatible. AGPL/GPL
dependencies SHALL not be linked into the server; optional CLIs may be invoked
as separate processes with documentation.

#### Scenario: pull request

- **WHEN** a dependency is added
- **THEN** CI checks the allow-list
- **AND** `NOTICE` is updated when attribution is required.
