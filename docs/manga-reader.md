# MangaDex chapter reader

MangaDex chapter pages are protected by a browser-verification challenge at the
edge, so the generic reverse proxy receives a challenge page instead of the
reader. PageGlyph therefore detects MangaDex chapter URLs and opens them in a
**native chapter reader** backed by the public MangaDex API.

Paste a chapter URL into `/web` (or a bare chapter UUID) and press Go. You can
also paste a title URL (`mangadex.org/title/<uuid>`) to browse its chapters.

## Title pages and chapter lists

A title URL (`/title/<uuid>`) opens a chapter list instead of a single chapter:

- Manga title, chapter count and available translated languages.
- A language selector; switching it refetches the feed for that language.
- Chapter rows with chapter number, optional title and page count; clicking one
  opens the chapter reader.
- The chapter reader has a **Chapters** button that returns to the list.

Feeds are fetched 500 chapters at a time (up to 3000 per title) so large titles
do not silently lose their tail. Neighbor discovery uses the same paginated
feed.

## Flow

1. The URL is matched as `mangadex.org/chapter/<uuid>` or
   `mangadex.org/title/<uuid>`.
2. The server calls `GET https://api.mangadex.org/at-home/server/<uuid>` and the
   chapter metadata endpoint, then returns page count, title, chapter number and
   the **original language**.
3. The reader renders the page images from
   `/web/manga/mangadex/original/<uuid>/<page>` (server-side fetch with a plain
   client UA; the CDN often omits `Content-Type`, so the server sniffs PNG/JPEG/
   WebP/GIF magic bytes).
4. **Translate visible** queues pages near the viewport. Each page is translated
   by the normal local pipeline:
   `/web/manga/mangadex/page/<uuid>/<page>?sourceLang=…&targetLang=…`
   returns the translated image directly as JPEG, with timings in
   `X-PageGlyph-Meta`.
5. The reader swaps the page image to the translated blob. Per-page toggles and
   the global Original / Translated buttons switch back and forth. A page that
   is idle or failed can be translated or retried from its own button.
6. Scrolling continues translating pages while auto mode is on; Cancel stops the
   queue and aborts in-flight requests. Re-translate clears the blobs and starts
   again.
7. Page jump (`Page N`), PageUp/PageDown, Home/End, Previous/Next chapter and a
   Chapters button are available. The next/previous chapters come from the
   paginated manga feed, skipping external or page-less chapters.
8. At most 24 translated page blobs are kept; the oldest non-current page is
   evicted and can be re-translated on demand. This keeps long chapters from
   growing browser memory without bound.

Only one page is translated at a time by default, so the local model is not
overloaded. The server render cache makes re-reads fast.

### Cancellation

When the reader cancels a page (or the request times out), the server sets a
cooperative cancel event. The pipeline checks it between OCR, translation,
render and cache write, so it stops before expensive rendering or caching. A
model call already in flight may still finish; the thread-based pipeline cannot
interrupt it mid-request.

## Why not the generic proxy or a headless browser?

| Approach | Result |
|---|---|
| Reverse proxy | MangaDex returns a JS browser-verification page; no reader DOM |
| Headless Chromium per session | could pass the challenge, but heavy and needs a browser service |
| **Public API + native reader** | no challenge, 93-page chapter, images and metadata available |

The generic proxy remains the path for other sites. A headless-browser mode is a
future option for challenge-protected sites without a public API.

## Privacy

- The chapter ID is sent to the MangaDex API; page images are fetched from the
  MangaDex CDN by the local server.
- OCR and translation run locally. No page content, chapter URL or screenshots
  are written to the repository.
- Translated images are held as browser object URLs and revoked when the chapter
  closes or is re-translated.

## Measured

One Korean webtoon page (690×2041) on an M4:

| Stage | Time |
|---|---:|
| OCR (hybrid) | 3.0 s |
| Translation (gemma4:e4b) | 20.8 s |
| Render | 1.7 s |
| **Total (cold)** | **26.3 s** |

A warm request on the main server measured 11.1 s (OCR 3.1 s, translation
6.4 s, render 1.2 s).

6 text groups. Korean OCR works best with the `hybrid` (Apple Vision) backend;
RapidOCR's default Chinese model may miss Hangul. Subsequent requests for the
same page and settings hit the server render cache. Longer chapters (93 pages) are translated lazily as the
reader scrolls.

## Limitations

- MangaDex-specific adapter. Other readers use the proxy or a future headless
  mode.
- API/CDN rate limits and challenge policy can change; failures are shown in the
  reader.
- One page at a time; a 93-page chapter is not translated instantly.
- Translation quality and OCR depend on the configured local models and source
  language (auto-set from the manga's `originalLanguage`).
- No next/previous-chapter navigation yet; paste the next chapter URL.
- The reader does not support MangaDex account features, comments or settings.

## Test

```bash
PAGEGLYPH_MANGA_URL='https://mangadex.org/chapter/<uuid>' \
PAGEGLYPH_URL=http://127.0.0.1:51044 \
  node extension/tests/manga-reader-e2e.mjs
```

The URL is supplied by the caller and is not stored in the repository.
