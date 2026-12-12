/**
 * PageGlyph background service worker / event page.
 *
 * Registers typed message handlers for content script communication.
 */
import {
  initBackgroundMessaging,
  registerHandler,
  sendToTab,
} from '../src/lib/messaging';
import { getSettings, saveSettings } from '../src/lib/storage';
import { checkHealth } from '../src/lib/health';
import {
  translateTexts,
  translateImage,
  fetchImageDataUrl,
} from '../src/lib/shared';

export default defineBackground(() => {
  console.log('[PageGlyph] Background script loaded');

  // Initialize the typed messaging dispatcher
  initBackgroundMessaging();

  // --- Register Handlers ---

  registerHandler('PG_GET_SETTINGS', async () => {
    try {
      const settings = await getSettings();
      return { ok: true, settings };
    } catch (error) {
      return { ok: false, error: String(error) };
    }
  });

  registerHandler('PG_SAVE_SETTINGS', async (data) => {
    try {
      const settings = await saveSettings(data.settings);
      return { ok: true, settings };
    } catch (error) {
      return { ok: false, error: String(error) };
    }
  });

  registerHandler('PG_HEALTH', async () => {
    try {
      const settings = await getSettings();
      const health = await checkHealth(settings);
      return {
        ok: health.ok,
        version: health.version,
        error: health.error,
        latencyMs: health.latencyMs,
      };
    } catch (error) {
      return { ok: false, error: String(error) };
    }
  });

  registerHandler('PG_TRANSLATE_TEXT', async (data) => {
    try {
      const settings = await getSettings();
      const translations = await translateTexts(
        settings,
        data.texts,
        data.sourceLang,
        data.targetLang,
      );
      return { ok: true, translations, backend: 'server' };
    } catch (error) {
      return { ok: false, error: String(error) };
    }
  });

  registerHandler('PG_TRANSLATE_IMAGE', async (data) => {
    try {
      const settings = await getSettings();
      const result = await translateImage(
        settings,
        data.dataUrl,
        data.sourceLang,
        data.targetLang,
      );
      return { ok: true, result };
    } catch (error) {
      return { ok: false, error: String(error) };
    }
  });

  registerHandler('PG_FETCH_IMAGE', async (data) => {
    try {
      const settings = await getSettings();
      const dataUrl = await fetchImageDataUrl(settings, data.url);
      return { ok: true, dataUrl };
    } catch (error) {
      return { ok: false, error: String(error) };
    }
  });

  registerHandler('PG_SET_BADGE', async (data, sender) => {
    if (sender.tab?.id) {
      chrome.action.setBadgeText({ tabId: sender.tab.id, text: data.text || '' });
      chrome.action.setBadgeBackgroundColor({ tabId: sender.tab.id, color: '#2f6f5e' });
    }
    return { ok: true };
  });

  registerHandler('PG_OPEN_OPTIONS', async () => {
    chrome.runtime.openOptionsPage();
    return { ok: true };
  });

  // Placeholder handlers for messages not yet fully migrated
  registerHandler('PG_TRANSLATE_PAGE', async () => ({ ok: true }));
  registerHandler('PG_REVERT_PAGE', async () => ({ ok: true }));
  registerHandler('PG_TRANSLATE_IMAGE_URL', async () => ({ ok: true }));
  registerHandler('PG_BROWSER_AI_STATUS', async () => ({ ok: true, available: false }));
  registerHandler('PG_BROWSER_AI_LOAD', async () => ({ ok: false, error: 'Browser AI not yet implemented' }));
  registerHandler('PG_PAGE_STATUS', async () => ({ ok: true, active: false, texts: 0, images: 0, overlays: 0 }));

  // --- Context Menu Setup ---

  chrome.runtime.onInstalled.addListener(() => {
    chrome.contextMenus.create({
      id: 'pageglyph-translate-page',
      title: 'Translate this page with PageGlyph',
      contexts: ['page'],
    });
    chrome.contextMenus.create({
      id: 'pageglyph-translate-image',
      title: 'Translate this image with PageGlyph',
      contexts: ['image'],
    });
  });

  chrome.contextMenus.onClicked.addListener(async (info, tab) => {
    if (!tab?.id) return;
    if (info.menuItemId === 'pageglyph-translate-page') {
      sendToTab(tab.id, 'PG_TRANSLATE_PAGE').catch(() => {});
    } else if (info.menuItemId === 'pageglyph-translate-image' && info.srcUrl) {
      sendToTab(tab.id, 'PG_TRANSLATE_IMAGE_URL', { url: info.srcUrl }).catch(() => {});
    }
  });
});
