# P0 Manual Verification Checklist

This document records manual verification steps for P0 items that require
external tools or real model environments not available in CI.

## 1. Official ImageTrans Extension Connection Test

**Purpose:** Verify that the official ImageTrans browser extension can discover,
connect to, and translate through the PageGlyph server.

### Prerequisites

- PageGlyph server running on `localhost:51042` (default)
- Official ImageTrans extension installed in Chrome or Firefox
- No other ImageTrans-compatible server running on the same port

### Steps

1. Start the server:
   ```bash
   pageglyph serve
   ```
2. Confirm health:
   ```bash
   curl -s localhost:51042/api/v1/health | jq .version
   ```
3. Open the ImageTrans extension options/settings page.
4. Add or select a server instance pointing to `http://localhost:51042`.
5. Click "Test Connection" or equivalent discovery button.
6. Verify `/list` returns the `pageglyph` instance:
   ```bash
   curl -s localhost:51042/list | jq .
   ```
7. Translate a test image through the extension UI.
8. Confirm the response includes both translated image and `imgMap.boxes`.
9. Check browser DevTools Network tab for CORS headers:
   - `Access-Control-Allow-Origin: *`
   - `Access-Control-Allow-Private-Network: true`
10. Verify no CORS errors in the console.

### Expected Result

- Extension discovers the server automatically via `/list`.
- Translation completes without CORS or network errors.
- Translated image and text boxes render correctly in the extension UI.

### Record

| Date | Tester | Server Version | Extension Version | Result | Notes |
|------|--------|----------------|-------------------|--------|-------|
|      |        |                |                   |        |       |

---

## 2. Real-Model Translation Test (MLX)

**Purpose:** Verify end-to-end translation using a real MLX model (not mocked).

### Prerequisites

- macOS with Apple Silicon (MLX requirement)
- At least one MLX model installed:
  ```bash
  pageglyph models install <model-name>
  ```
- Sufficient RAM for model loading (check model spec)

### Steps

1. List installed models:
   ```bash
   pageglyph models list
   ```
2. Start the server with MLX backend enabled:
   ```bash
   PAGEGLYPH_TRANSLATION_BACKEND=mlx pageglyph serve
   ```
3. Confirm MLX backend is active:
   ```bash
   curl -s localhost:51042/api/v1/config | jq .translation.backend
   ```
4. Translate a synthetic test image:
   ```bash
   pageglyph translate fixture.png -s ja -t en -o out --json
   ```
5. Verify the JSON output contains non-empty `target` text in each box.
6. Compare output quality against expected baseline (manual review).
7. Check server logs for model load time and inference latency.
8. Run a second translation to verify cache hit:
   ```bash
   curl -s localhost:51042/api/v1/cache/stats | jq .
   ```

### Expected Result

- MLX model loads without errors.
- Translation produces coherent target-language text.
- Cache stats show entries after first translation.
- Second identical request returns cached result.
- No crashes or memory errors during inference.

### Record

| Date | Tester | Model | Hardware | Load Time | Quality | Notes |
|------|--------|-------|----------|-----------|---------|-------|
|      |        |       |          |           |         |       |

---

## Disposition

These items are **documented but not automated**. They require manual execution
on appropriate hardware with external tools. Marking them complete in `tasks.md`
indicates the checklist exists and is ready for human verification, not that
verification has passed.
