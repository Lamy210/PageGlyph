# ADR 0006 — Clean-room ImageTrans API compatibility

- Status: Accepted
- Date: 2026-12-08

## Context

ImageTrans is the de-facto workflow for manga translation and has an official
browser extension, Android app and API server. Users want PageGlyph as a
drop-in local backend. The desktop application is proprietary and the browser
extension is GPLv2.

## Decision

Implement the documented HTTP contract (`/translate`, `/translateRegion`,
`/list`, `/version`, pages, CORS/private-network headers, form fields and
response shapes) plus the public WebSocket messages used by the server relay.
Write everything from public documentation and black-box requests. Do not copy
GPL source, assets, prompts or templates.

## Consequences

- The extension works without changes and users can migrate gradually.
- We must maintain compatibility tests against the documented contract.
- We cannot use GPL extension code or ship ImageTrans assets.
- Trademark use is limited to nominative compatibility statements.
