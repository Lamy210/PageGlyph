/**
 * PageGlyph background service worker / event page.
 *
 * Thin TypeScript wrapper preserving existing background.js logic.
 * Full migration of internal functions happens in subsequent tasks.
 */

export default defineBackground(() => {
  // The actual implementation remains in background.js during transition.
  // This entrypoint satisfies WXT's build requirements while we migrate.
  console.log('[PageGlyph] Background script loaded (TS wrapper)');
});
