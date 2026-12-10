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

### Requirement: Authentication and administration boundary

Loopback requests SHALL work without a token only when `server.public` is false.
A public server SHALL require a bearer token or `X-PageGlyph-Token` for every
API request, including loopback-looking requests that arrive through a
same-host reverse proxy. Public binding without a token SHALL be refused at
startup. Administration endpoints SHALL reject untrusted `Host` values and
cross-origin browser requests as described in the scenarios.

#### Scenario: LAN attacker

- **WHEN** a non-loopback client calls `/v1/translate` without the token
- **THEN** the response is 401
- **AND** no OCR or model work is performed.

#### Scenario: public server behind a proxy

- **WHEN** `server.public=true` and the request reaches the server from a
  loopback proxy address
- **THEN** the token is still required.

#### Scenario: cross-origin administration

- **WHEN** a page on `https://evil.example` requests `/api/v1/config` or
  `/api/v1/cache/clear`
- **THEN** the response is 403
- **AND** configuration is not disclosed and the cache is not cleared.

#### Scenario: DNS rebinding

- **WHEN** a browser reaches the loopback server with an untrusted `Host`
- **THEN** administration is rejected even if the peer address is loopback.

#### Scenario: extension compatibility

- **WHEN** the browser extension calls `/api/v1/translate/text` from its
  `chrome-extension://` origin on a non-public server
- **THEN** the request is accepted without a token.

#### Scenario: public ImageTrans through a proxy

- **WHEN** `server.public=true` and `/translate` arrives from a loopback proxy
  address without the token
- **THEN** the response is unauthorized.

#### Scenario: local file path on a public server

- **WHEN** a public server receives `src=/path/on/server` or `/v1/ocr` with a
  local file path
- **THEN** the request is rejected without reading the file.

#### Scenario: administration endpoint scope

- **WHEN** a request reaches an administration endpoint (`/api/v1/config`,
  `/api/v1/status`, `/api/v1/cache/*` or `/api/v1/diagnostics/*`)
- **THEN** the `Host` and origin checks for administration apply
- **AND** compatibility endpoints keep accepting extension origins so
  ImageTrans and the browser extension continue to work.

#### Scenario: trusted Host values

- **WHEN** the server is not public and a request's `Host` is not a loopback
  name, `server.host`, or an entry in `server.allowed_hosts`
- **THEN** the administration request is rejected.

#### Scenario: cross-origin and null origins

- **WHEN** a browser request to an administration endpoint is cross-origin,
  including a `null` origin, and the origin is neither loopback, listed in
  `server.cors_origins`, nor same-origin
- **THEN** the request is rejected.

### Requirement: Request body limits

The server SHALL reject request bodies larger than `server.max_upload_mb` plus a
small multipart overhead before a route reads or decodes them. It SHALL check
`Content-Length` and also count streamed bytes so omitting the header does not
bypass the limit.

#### Scenario: chunked oversize upload

- **WHEN** a client streams a body above the limit without `Content-Length`
- **THEN** the response is 413 on JSON and multipart routes alike
- **AND** no route receives the complete body.

#### Scenario: aggregate batch size

- **WHEN** a batch request's total body exceeds the limit even though each file
  is individually allowed
- **THEN** the response is 413 before processing.

#### Scenario: oversize JSON image

- **WHEN** a base64 image body exceeds the limit
- **THEN** the response is 413
- **AND** no image decode is attempted.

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
reject loopback, private, link-local, multicast, reserved, CGNAT (including
`100.64.0.0/10`) and unspecified addresses unless
`server.allow_private_image_fetch` is enabled, validate the actual connected
peer before reading the body, cap the redirect count and response size, accept
only `image/*`, and never log the URL.

#### Scenario: private address

- **WHEN** a client submits `http://127.0.0.1/secret.png`
- **THEN** the response is 403
- **AND** no request is made to the address.

#### Scenario: DNS rebinding during fetch

- **WHEN** a host passes the pre-connect check but the connected peer is a
  private address
- **THEN** the fetch is aborted before the response body is read
- **AND** the response is 403.

#### Scenario: oversize image

- **WHEN** the remote image exceeds `server.max_upload_mb`
- **THEN** the response is 413
- **AND** the partial body is discarded.

#### Scenario: redirect to a private address

- **WHEN** a fetch is redirected
- **THEN** every redirect target is re-validated before it is followed.

#### Scenario: environment proxy is not inherited

- **WHEN** an outbound client is created for the web proxy or image fetcher
- **THEN** it SHALL NOT inherit `HTTP(S)_PROXY` from the environment.

#### Scenario: validated IP literal dialed

- **WHEN** the web proxy or image fetcher connects
- **THEN** it resolves and validates at connect time and dials only the
  validated IP literal
- **AND** the original hostname remains the TLS SNI/certification name, Host
  header and pool origin.

### Requirement: Dependency and model licence policy

New runtime dependencies SHALL be Apache-2.0/MIT/BSD/OFL-compatible. AGPL/GPL
dependencies SHALL not be linked into the server; optional CLIs may be invoked
as separate processes with documentation.

#### Scenario: pull request

- **WHEN** a dependency is added
- **THEN** CI checks the allow-list
- **AND** `NOTICE` is updated when attribution is required.
