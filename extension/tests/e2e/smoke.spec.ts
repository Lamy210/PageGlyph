import { test, expect } from '@playwright/test';

test.describe('PageGlyph Extension Smoke Test', () => {
  test('extension loads and content script injects PageGlyphShared', async ({ page, browserName }) => {
    test.skip(browserName !== 'chromium', 'Chrome-specific test');

    // Navigate to a simple page
    await page.goto('https://example.com');

    // Wait for content script to load
    await page.waitForTimeout(1000);

    // Check that the legacy content.js injected globalThis.PageGlyphShared
    const hasShared = await page.evaluate(() => {
      return typeof (globalThis as any).PageGlyphShared !== 'undefined';
    });

    expect(hasShared).toBe(true);
  });

  test('popup opens and renders', async ({ context, browserName }) => {
    test.skip(browserName !== 'chromium', 'Chrome-specific test');

    // Get the extension ID from the service worker
    const swTarget = await context.waitForEvent('serviceworker');
    const extensionId = swTarget.url().split('/')[2];

    // Open the popup
    const popupPage = await context.newPage();
    await popupPage.goto(`chrome-extension://${extensionId}/popup.html`);

    // Verify the popup loaded (legacy popup.js creates #app div)
    const appDiv = await popupPage.$('#app');
    expect(appDiv).not.toBeNull();

    await popupPage.close();
  });
});
