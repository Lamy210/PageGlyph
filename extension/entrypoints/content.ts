/**
 * PageGlyph content script entrypoint.
 *
 * Thin TypeScript wrapper. Full migration happens in subsequent tasks.
 */

export default defineContentScript({
  matches: ['<all_urls>'],
  runAt: 'document_idle',
  allFrames: true,
  matchAboutBlank: true,
  main() {
    // Content script logic will be migrated here from content.js
    console.log('[PageGlyph] Content script loaded (TS wrapper)');
  },
});
