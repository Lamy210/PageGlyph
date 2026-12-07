# ImageTrans Compatibility

## Purpose

Allow the official ImageTrans Chrome/Firefox extension, ImageTrans Android
(server mode) and existing scripts to use PageGlyph as a translation backend
without changes.

## Requirements

### Requirement: Full-image translation endpoint

The server SHALL expose `POST /translate` accepting
`application/x-www-form-urlencoded` with `src` (base64 data URI or local path),
`sourceLang`, `targetLang`, `withoutImage`, `displayName`, `password`, `apis`,
`template`, `workflow`, `projectSettings`, `saveToFile`, `type` and `callback`.

#### Scenario: translated image and boxes

- **WHEN** a client posts a valid image with `sourceLang=ja&targetLang=en`
- **THEN** the response is JSON with `success: true`
- **AND** contains `img` (base64, no data-URI prefix) and `imgMap.boxes`
- **AND** each box has `text`, `target`, `geometry {X,Y,width,height}`.

#### Scenario: text-only mode

- **WHEN** `withoutImage=true`
- **THEN** no `img` field is returned
- **AND** `imgMap.boxes` still contains source and translated text.

#### Scenario: HTML response

- **WHEN** `type=html`
- **THEN** the body is `<img src="data:<mime>;base64,...">`.

#### Scenario: JSONP response

- **WHEN** `callback=cb`
- **THEN** the body is `cb({...json...})` with `text/html` content type.

#### Scenario: error contract

- **WHEN** the image cannot be decoded or translation fails
- **THEN** the response is JSON with `success: false` and a human-readable `message`
- **AND** the HTTP status remains 200 so the official extension can display the message.

### Requirement: Region translation endpoint

The server SHALL expose `POST /translateRegion` with `base64`, `sourceLang`,
`targetLang`, `displayName` and `password`.

#### Scenario: region map

- **WHEN** a crop is posted
- **THEN** the response is `{success: true, regionMap: {source, target: [{engine, text}]}}`
- **AND** `target` contains at least one engine result when text was recognised.

### Requirement: Instance and metadata endpoints

The server SHALL expose `GET /list` returning an array of
`{name, displayName, running}`, `GET /version` returning an API version string,
and the pages `/index`, `/translator`, `/scantranslator`, `/settings`.

#### Scenario: extension discovers the server

- **WHEN** the extension requests `/list`
- **THEN** it receives at least one instance named `pageglyph` with `displayName: default`.

### Requirement: Browser CORS and private network access

All ImageTrans endpoints SHALL send
`Access-Control-Allow-Origin: *`,
`Access-Control-Allow-Private-Network: true`, and handle `OPTIONS` with 204.

#### Scenario: Chrome local network preflight

- **WHEN** the extension sends an `OPTIONS` preflight from a public page to `127.0.0.1`
- **THEN** the response allows the origin and the private-network header
- **AND** the subsequent POST is not blocked by CORS.

### Requirement: Desktop WebSocket compatibility (P0 stretch)

The server SHALL accept ImageTrans desktop clients that connect over WebSocket
and announce `set_name_and_password`, and SHALL relay `Translate` /
`TranslateRegion` calls defined by the B4J `RunFunction` protocol.

#### Scenario: desktop instance registration

- **WHEN** a desktop client registers with `{name, password}`
- **THEN** it appears in `/list` and can receive translation jobs.

### Requirement: No GPL contamination

The implementation SHALL be written from the public HTTP/WebSocket protocol
description and observed requests only.

#### Scenario: licence audit

- **WHEN** the repository is scanned
- **THEN** no source file is copied from the GPL ImageTrans extension
- **AND** `NOTICE` records the compatibility target without claiming affiliation.
