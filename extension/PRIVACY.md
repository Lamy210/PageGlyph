# PageGlyph Privacy Policy

**Last updated:** 2026-12-13

## Summary

PageGlyph is a local-first browser extension. **No page content, images, or translations leave your computer unless you explicitly configure a remote server.** The default configuration connects only to `http://127.0.0.1:51042` (your own machine).

## What PageGlyph accesses

- **Active tab content**: When you click "Translate page", the extension reads the current tab's DOM text, images, canvas, and SVG elements to send them to your configured PageGlyph server for translation.
- **Storage**: Extension settings (server URL, language preferences, toggle states) are stored in your browser's `chrome.storage.sync` / `browser.storage.sync`. No data leaves the browser through this API.
- **Cross-origin images** (optional): If you grant the optional host permission, the extension fetches cross-origin images referenced on pages you translate. These images are sent only to your configured PageGlyph server.
- **PDF files**: PDFs you select for translation are uploaded to your configured PageGlyph server. The translated result is displayed locally.

## What PageGlyph does NOT do

- **No analytics or telemetry**: The extension contains no tracking code, analytics SDKs, or beacon requests.
- **No third-party services**: By default, the extension communicates only with `127.0.0.1:51042`. You may optionally configure a different server URL; that server receives only the content you explicitly translate.
- **No background data collection**: The extension does not monitor browsing history, form inputs, or any page you do not actively translate.
- **No cookies or fingerprinting**: The extension does not set cookies or collect browser fingerprints.
- **No external script injection**: All translation logic runs through the bundled content script and your local server.

## Browser AI mode (experimental)

If you enable the in-browser WebLLM or WASM backend:
- Model weights are downloaded from the model host (e.g., Hugging Face) **only once**, after you explicitly consent.
- Translation inference runs entirely in your browser via WebGPU or WASM.
- No text or images are sent to any server when using browser AI mode.

## Data retention

- Translated content exists only in your browser session. Reverting a page or closing the tab discards all translated state.
- PDF translations are held as temporary blob URLs and revoked when you close the PDF viewer tab.
- Settings persist in browser sync storage until you clear them or uninstall the extension.

## Permissions rationale

| Permission | Purpose |
|---|---|
| `storage` | Save and load user settings |
| `activeTab` | Access the current tab when you click Translate |
| `scripting` | Inject the content script into pages for translation |
| `contextMenus` | Add "Translate image" and "Translate PDF" context menu items |
| `offscreen` (Chrome) | Run WebLLM/WASM inference in an offscreen document |
| Host permissions (`127.0.0.1:51042`) | Connect to the local PageGlyph server |
| Optional host permissions (`http://*/*`, `https://*/*`) | Fetch cross-origin images for translation (user-granted) |

## Contact

For questions about this privacy policy or PageGlyph security practices, open an issue at [github.com/Lamy210/PageGlyph](https://github.com/Lamy210/PageGlyph).
