# ADR 0008 — Manifest V3 extension shared across Chrome and Firefox

- Status: Proposed (P2)
- Date: 2026-12-08

## Context

Chrome requires MV3; Firefox 128+ supports MV3 with an event-page background.
Firefox still has some MV3 gaps (e.g. blocking webRequest). Page translation
needs DOM access, background network calls to localhost, and PDF handling.

## Decision

Use one TypeScript codebase built with WXT/Vite, targeting MV3 for both
browsers. Content scripts perform DOM work only; all network calls go through
the background context (service worker on Chrome, event page on Firefox) to
avoid Chrome's content-script CORS and Local Network Access restrictions.
Bundle pdf.js (Apache-2.0) for PDF viewing instead of scripting built-in
viewers.

## Consequences

- Shared UI/logic and one CI pipeline, with browser-specific manifest tweaks.
- Background lifetime limits require stateless requests and explicit queues.
- Firefox PDF interception needs a user action or optional permission; Chrome
  can use the newer mimeHandler API.
- No remote code; store review is simpler.
