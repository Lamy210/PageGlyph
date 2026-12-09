# ADR 0011 — Native manga reader for challenge-protected sites

- Status: Accepted
- Date: 2026-12-08

## Context

The browser-like web UI uses a reverse proxy. MangaDex chapter pages answer the
proxy with a JavaScript browser-verification page instead of the reader, so the
bridge cannot see or translate the page. The site does, however, expose a public
API with chapter metadata and page image URLs.

## Options

| Option | Works | Cost | Coverage |
|---|---|---|---|
| Reverse proxy | no (challenge) | low | all sites |
| Headless Chromium per session | yes | high (browser service, RAM) | broad |
| **Public API + native reader** | yes for MangaDex | medium | MangaDex chapters |
| Browser extension | yes | install required | broad |

## Decision

- Detect `mangadex.org/chapter/<uuid>` (or a bare UUID) in the web UI and open a
  native reader instead of the proxy. Also detect `mangadex.org/title/<uuid>`
  and show a chapter list with a language selector; feeds are paginated 500 at
  a time.
- Fetch chapter data from `api.mangadex.org` with a plain client UA. A
  browser-like UA triggers the challenge; the plain UA does not.
- Serve original and translated pages through the local server. The server
  fetches CDN images, sniffs the media type when `Content-Type` is missing, and
  returns translated JPEGs with timings.
- Translate lazily, one page at a time, with per-page status, per-page and
  global original/translated toggles, per-page translate/retry, page jump,
  keyboard navigation, previous/next chapter (from the manga feed) and cancel
  and re-translate.
- Keep at most 24 translated page blobs and evict the oldest non-current page.
- Propagate client cancellation and timeouts with a cooperative cancel event
  checked between pipeline stages.
- Keep the generic proxy for all other sites. A headless-browser mode remains a
  future option for challenge-protected sites without an API.

## Evidence

A 93-page chapter was read and the first 690×2041 page translated in 26.3 s
(OCR 3.0 s, translation 20.8 s, render 1.7 s). The reader E2E verified page
loading, translation, per-page original restore and global Original.

## Consequences

- MangaDex chapters work without the extension and without solving the challenge
  in PageGlyph.
- The adapter is site-specific; other readers still need the proxy or a headless
  mode.
- API/CDN policy can change; errors are surfaced in the reader.
- Translation is lazy and model-bound; a long chapter takes time but remains
  responsive and cancellable.
- No account features, comments or next-chapter navigation yet.
