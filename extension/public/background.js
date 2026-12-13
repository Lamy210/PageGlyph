/* PageGlyph background service worker / event page. */
if (typeof PageGlyphShared === "undefined" && typeof importScripts === "function") {
  importScripts("lib/shared.js");
}

const S = globalThis.PageGlyphShared;
const imageCache = new Map();
const MAX_CACHE = 40;
//: Refuse to pull enormous files into the service worker or the local server.
const MAX_IMAGE_BYTES = 20 * 1024 * 1024;
const IMAGE_DATA_URL = /^data:image\/[a-z0-9.+-]+;base64,/i;
const BROWSER_ENGINES = new Set(["webllm", "wasm"]);
let browserError = "";
let offscreenCreating = null;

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
  // Task 20: PDF context menu entries for Firefox action and Chrome path
  chrome.contextMenus.create({
    id: "pageglyph-translate-pdf-page",
    title: "Translate this PDF with PageGlyph",
    contexts: ["page"],
    documentUrlPatterns: ["*://*/*.pdf", "*://*/*.PDF", "file:///*/*.pdf"],
  });
  chrome.contextMenus.create({
    id: "pageglyph-translate-pdf-link",
    title: "Translate linked PDF with PageGlyph",
    contexts: ["link"],
    targetUrlPatterns: ["*://*/*.pdf", "*://*/*.PDF", "file:///*/*.pdf"],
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
  } else if (info.menuItemId === "pageglyph-translate-pdf-page") {
    // Task 20: Open PDF viewer for the current tab's PDF URL
    const pdfUrl = tab.url || info.pageUrl;
    if (pdfUrl) {
      const viewerUrl = chrome.runtime.getURL("pdf.html?file=" + encodeURIComponent(pdfUrl));
      chrome.tabs.create({ url: viewerUrl });
    }
  } else if (info.menuItemId === "pageglyph-translate-pdf-link" && info.linkUrl) {
    // Task 20: Open PDF viewer for a linked PDF
    const viewerUrl = chrome.runtime.getURL("pdf.html?file=" + encodeURIComponent(info.linkUrl));
    chrome.tabs.create({ url: viewerUrl });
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

async function fetchDirectImage(url) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 20000);
  try {
    const response = await fetch(url, { credentials: "omit", signal: controller.signal });
    if (!response.ok) throw new Error(`image fetch failed: HTTP ${response.status}`);
    const type = (response.headers.get("content-type") || "")
      .split(";", 1)[0]
      .trim()
      .toLowerCase();
    if (!type.startsWith("image/")) throw new Error("remote URL is not an image");
    const declared = Number(response.headers.get("content-length") || 0);
    if (declared > MAX_IMAGE_BYTES) throw new Error("image is too large");
    const buffer = await response.arrayBuffer();
    if (buffer.byteLength > MAX_IMAGE_BYTES) throw new Error("image is too large");
    return `data:${type};base64,${await arrayBufferToBase64(buffer)}`;
  } finally {
    clearTimeout(timer);
  }
}

async function fetchImageAsDataUrl(url, settings) {
  if (typeof url !== "string" || !url) throw new Error("image URL is required");
  if (url.startsWith("data:")) {
    if (!IMAGE_DATA_URL.test(url)) throw new Error("unsupported data URL");
    if (url.length > MAX_IMAGE_BYTES * 1.4) throw new Error("image is too large");
    return url;
  }
  if (!S.isAllowedImageUrl(url)) throw new Error("unsupported image URL");
  try {
    return await fetchDirectImage(url);
  } catch (directError) {
    // Cross-origin images without CORS headers fail here; the local server can
    // fetch them instead.  Server-side SSRF/size checks apply there too.
    console.debug("PageGlyph direct image fetch failed, using server", directError);
    return await S.fetchImageDataUrl(settings, url);
  }
}

function remember(key, value) {
  if (imageCache.size >= MAX_CACHE) {
    const oldest = imageCache.keys().next().value;
    imageCache.delete(oldest);
  }
  imageCache.set(key, value);
}

async function ensureOffscreen() {
  if (!chrome.offscreen) throw new Error("this browser has no offscreen document support");
  if (chrome.offscreen.hasDocument && (await chrome.offscreen.hasDocument())) return;
  if (!offscreenCreating) {
    offscreenCreating = chrome.offscreen
      .createDocument({
        url: "offscreen.html",
        reasons: ["WORKERS"],
        justification: "Run the optional in-browser translation model.",
      })
      .catch((error) => {
        // Another context may have created it between the check and the call.
        if (!String(error && error.message).includes("single offscreen")) throw error;
      })
      .finally(() => {
        offscreenCreating = null;
      });
  }
  await offscreenCreating;
}

async function browserTranslate(settings, texts, sourceLang, targetLang) {
  if (!settings.browserConsent) throw new Error("browser model download is not allowed yet");
  if (!BROWSER_ENGINES.has(settings.browserBackend)) {
    throw new Error(`unknown browser backend: ${settings.browserBackend}`);
  }
  await ensureOffscreen();
  const response = await chrome.runtime.sendMessage({
    type: "PG_AI_TRANSLATE",
    target: "offscreen",
    engine: settings.browserBackend,
    model: settings.browserModel,
    texts: texts || [],
    sourceLang,
    targetLang,
  });
  if (!response || !response.ok) {
    throw new Error((response && response.error) || "browser translation failed");
  }
  return response.translations || [];
}

async function browserStatus() {
  if (!chrome.offscreen) {
    return { ok: true, available: false, error: "offscreen unavailable" };
  }
  await ensureOffscreen();
  const response = await chrome.runtime.sendMessage({ type: "PG_AI_STATUS", target: "offscreen" });
  return { ok: true, available: true, lastError: browserError, progress: response && response.progress };
}

async function browserLoad(settings) {
  if (!settings.browserConsent) throw new Error("browser model download is not allowed yet");
  if (settings.browserBackend === "server") throw new Error("no browser backend selected");
  await ensureOffscreen();
  // Fire and forget: progress is polled through PG_BROWSER_AI_STATUS.
  chrome.runtime
    .sendMessage({
      type: "PG_AI_LOAD",
      target: "offscreen",
      engine: settings.browserBackend,
      model: settings.browserModel,
    })
    .catch(() => {});
  return true;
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
      if (settings.browserBackend && settings.browserBackend !== "server" && settings.browserConsent) {
        try {
          const translations = await browserTranslate(
            settings,
            message.texts || [],
            message.sourceLang,
            message.targetLang
          );
          browserError = "";
          return { ok: true, translations, backend: settings.browserBackend };
        } catch (error) {
          // A missing model, disabled WebGPU or a failed download must never
          // break translation; fall back to the local server.
          browserError = String(error.message || error);
          console.debug("PageGlyph browser translation fell back to server", browserError);
        }
      }
      try {
        const translations = await S.translateTexts(
          settings,
          message.texts || [],
          message.sourceLang,
          message.targetLang
        );
        return {
          ok: true,
          translations,
          backend: "server",
          browserError: browserError || undefined,
        };
      } catch (error) {
        return { ok: false, error: String(error.message || error) };
      }
    }
    case "PG_BROWSER_AI_STATUS": {
      try {
        return await browserStatus();
      } catch (error) {
        return { ok: false, error: String(error.message || error) };
      }
    }
    case "PG_BROWSER_AI_LOAD": {
      try {
        await browserLoad(settings);
        return { ok: true };
      } catch (error) {
        return { ok: false, error: String(error.message || error) };
      }
    }
    case "PG_FETCH_IMAGE": {
      try {
        return { ok: true, dataUrl: await fetchImageAsDataUrl(message.url, settings) };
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
  // Offscreen progress/status messages are not requests for this worker.
  if (String(message.type).startsWith("PG_AI_")) return false;
  handle(message, sender)
    .then(sendResponse)
    .catch((error) => sendResponse({ ok: false, error: String(error.message || error) }));
  return true;
});
