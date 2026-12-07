/* PageGlyph background service worker / event page. */
if (typeof PageGlyphShared === "undefined" && typeof importScripts === "function") {
  importScripts("lib/shared.js");
}

const S = globalThis.PageGlyphShared;
const imageCache = new Map();
const MAX_CACHE = 40;

chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.create({
    id: "pageglyph-translate-page",
    title: "Translate this page with PageGlyph",
    contexts: ["page"],
  });
  chrome.contextMenus.create({
    id: "pageglyph-translate-image",
    title: "Translate this image with PageGlyph",
    contexts: ["image"],
  });
});

chrome.contextMenus.onClicked.addListener(async (info, tab) => {
  if (!tab || !tab.id) return;
  if (info.menuItemId === "pageglyph-translate-page") {
    chrome.tabs.sendMessage(tab.id, { type: "PG_TRANSLATE_PAGE" }).catch(() => {});
  } else if (info.menuItemId === "pageglyph-translate-image" && info.srcUrl) {
    chrome.tabs
      .sendMessage(tab.id, { type: "PG_TRANSLATE_IMAGE_URL", url: info.srcUrl })
      .catch(() => {});
  }
});

async function arrayBufferToBase64(buffer) {
  const bytes = new Uint8Array(buffer);
  let binary = "";
  const chunk = 0x8000;
  for (let i = 0; i < bytes.length; i += chunk) {
    binary += String.fromCharCode.apply(null, bytes.subarray(i, i + chunk));
  }
  return btoa(binary);
}

async function fetchImageAsDataUrl(url) {
  if (url.startsWith("data:")) return url;
  const response = await fetch(url, { credentials: "omit" });
  if (!response.ok) throw new Error(`image fetch failed: HTTP ${response.status}`);
  const type = response.headers.get("content-type") || "image/png";
  const base64 = await arrayBufferToBase64(await response.arrayBuffer());
  return `data:${type};base64,${base64}`;
}

function remember(key, value) {
  if (imageCache.size >= MAX_CACHE) {
    const oldest = imageCache.keys().next().value;
    imageCache.delete(oldest);
  }
  imageCache.set(key, value);
}

async function handle(message, sender) {
  const settings = await S.getSettings();
  switch (message.type) {
    case "PG_GET_SETTINGS":
      return { ok: true, settings };
    case "PG_SAVE_SETTINGS":
      return { ok: true, settings: await S.saveSettings(message.settings || {}) };
    case "PG_HEALTH":
      try {
        return { ok: true, health: await S.health(settings) };
      } catch (error) {
        return { ok: false, error: String(error.message || error) };
      }
    case "PG_TRANSLATE_TEXT": {
      try {
        const translations = await S.translateTexts(
          settings,
          message.texts || [],
          message.sourceLang,
          message.targetLang
        );
        return { ok: true, translations };
      } catch (error) {
        return { ok: false, error: String(error.message || error) };
      }
    }
    case "PG_FETCH_IMAGE": {
      try {
        return { ok: true, dataUrl: await fetchImageAsDataUrl(message.url) };
      } catch (error) {
        return { ok: false, error: String(error.message || error) };
      }
    }
    case "PG_TRANSLATE_IMAGE": {
      const key = S.hashString(
        `${message.dataUrl.length}:${message.dataUrl.slice(-96)}:${settings.targetLang}:${settings.serverUrl}`
      );
      if (imageCache.has(key)) return { ok: true, result: imageCache.get(key) };
      try {
        const result = await S.translateImage(
          settings,
          message.dataUrl,
          message.sourceLang,
          message.targetLang
        );
        remember(key, result);
        return { ok: true, result };
      } catch (error) {
        return { ok: false, error: String(error.message || error) };
      }
    }
    case "PG_SET_BADGE":
      if (sender.tab && sender.tab.id) {
        chrome.action.setBadgeText({ tabId: sender.tab.id, text: message.text || "" });
        chrome.action.setBadgeBackgroundColor({ tabId: sender.tab.id, color: "#2f6f5e" });
      }
      return { ok: true };
    case "PG_OPEN_OPTIONS":
      chrome.runtime.openOptionsPage();
      return { ok: true };
    default:
      return { ok: false, error: `unknown message: ${message.type}` };
  }
}

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  if (!message || !message.type) return false;
  handle(message, sender)
    .then(sendResponse)
    .catch((error) => sendResponse({ ok: false, error: String(error.message || error) }));
  return true;
});
