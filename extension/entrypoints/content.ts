/**
 * PageGlyph content script entrypoint.
 *
 * Uses typed messaging client to communicate with background.
 */
import { sendToBackground } from '../src/lib/messaging';

export default defineContentScript({
  matches: ['<all_urls>'],
  runAt: 'document_idle',
  allFrames: true,
  matchAboutBlank: true,
  main() {
    console.log('[PageGlyph] Content script loaded');

    // Listen for commands from background (context menu, popup)
    chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
      if (!message || !message.type) return false;

      switch (message.type) {
        case 'PG_TRANSLATE_PAGE':
          console.log('[PageGlyph] Translate page requested');
          // TODO: Wire to actual translation logic in Task 5+
          sendResponse({ ok: true });
          return true;

        case 'PG_REVERT_PAGE':
          console.log('[PageGlyph] Revert page requested');
          // TODO: Wire to actual revert logic in Task 5+
          sendResponse({ ok: true });
          return true;

        case 'PG_TRANSLATE_IMAGE_URL':
          console.log('[PageGlyph] Translate image URL requested:', message.url);
          // TODO: Wire to actual image translation logic in Task 5+
          sendResponse({ ok: true });
          return true;

        default:
          return false;
      }
    });

    // Expose typed client for use by other modules during migration
    (globalThis as any).__pgSendToBackground = sendToBackground;
  },
});
