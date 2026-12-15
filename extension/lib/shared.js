/* Shared helpers for background, popup, options and content scripts. */
(function (global) {
  "use strict";

  const DEFAULT_SETTINGS = {
    serverUrl: "http://127.0.0.1:51042",
    token: "",
    sourceLang: "auto",
    targetLang: "en",
    translateText: true,
    translateImages: true,
    translateCanvas: true,
    translateSvg: true,
    displayMode: "replace", // replace | bilingual
    autoTranslateSites: [],
    minImageSize: 100,
    //: Translate the viewport (and a 600 px prefetch margin) first.  When
    //: false the rest is translated right after; when true it waits for scroll.
    lazyTranslate: false,
    //: Optional in-browser translation.  "server" keeps everything local to the
    //: PageGlyph server; the other values run a model in the browser.
    browserBackend: "server",
    browserModel: "Qwen2.5-1.5B-Instruct-q4f16_1-MLC",
    browserConsent: false,
  };

  async function getSettings() {
    const stored = await chrome.storage.sync.get(DEFAULT_SETTINGS);
    return { ...DEFAULT_SETTINGS, ...stored };
  }

  async function saveSettings(values) {
    await chrome.storage.sync.set(values);
    return getSettings();
  }

  function apiUrl(settings, path) {
    return String(settings.serverUrl || DEFAULT_SETTINGS.serverUrl).replace(/\/+$/, "") + path;
  }

  function headers(settings, extra) {
    const out = { ...(extra || {}) };
    if (settings.token) out["Authorization"] = `Bearer ${settings.token}`;
    return out;
  }

  const RETRYABLE_STATUS = new Set([429, 503]);
  const MAX_RETRIES = 2;
  const MAX_RETRY_WAIT_MS = 5000;

  function retryDelayMs(response) {
    const header = response.headers.get("retry-after");
    const seconds = Number(header);
    if (Number.isFinite(seconds) && seconds > 0) {
      return Math.min(seconds * 1000, MAX_RETRY_WAIT_MS);
    }
    return 1000;
  }

  async function apiFetch(settings, path, options) {
    let attempt = 0;
    for (;;) {
      const response = await fetch(apiUrl(settings, path), {
        ...options,
        headers: headers(settings, options && options.headers),
      });
      if (response.ok) return response;
      if (RETRYABLE_STATUS.has(response.status) && attempt < MAX_RETRIES) {
        attempt += 1;
        await new Promise((resolve) => setTimeout(resolve, retryDelayMs(response)));
        continue;
      }
      let message = `HTTP ${response.status}`;
      try {
        const body = await response.json();
        message = (body.error && body.error.message) || body.detail || message;
      } catch (_) {
        /* not JSON */
      }
      const error = new Error(message);
      error.status = response.status;
      throw error;
    }
  }

  async function health(settings) {
    const response = await apiFetch(settings, "/api/v1/health");
    return response.json();
  }

  async function translateTexts(settings, texts, sourceLang, targetLang) {
    if (!texts.length) return [];
    const response = await apiFetch(settings, "/api/v1/translate/text", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        texts,
        sourceLang: sourceLang || settings.sourceLang,
        targetLang: targetLang || settings.targetLang,
      }),
    });
    const data = await response.json();
    return data.translations || [];
  }

  async function translateImage(settings, dataUrl, sourceLang, targetLang) {
    const response = await apiFetch(settings, "/api/v1/translate/image", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        image: dataUrl,
        sourceLang: sourceLang || settings.sourceLang,
        targetLang: targetLang || settings.targetLang,
      }),
    });
    return response.json();
  }

  async function fetchImageDataUrl(settings, url) {
    const response = await apiFetch(settings, "/api/v1/fetch-image", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url }),
    });
    const data = await response.json();
    return data.dataUrl;
  }

  function chunk(items, size) {
    const out = [];
    for (let i = 0; i < items.length; i += size) out.push(items.slice(i, i + size));
    return out;
  }

  function hashString(value) {
    let hash = 2166136261;
    for (let i = 0; i < value.length; i++) {
      hash ^= value.charCodeAt(i);
      hash = Math.imul(hash, 16777619);
    }
    return (hash >>> 0).toString(16);
  }

  function hasTranslatableChars(text) {
    return /[\p{L}\p{N}]/u.test(String(text || ""));
  }

  function isVisible(element) {
    if (!element || !element.isConnected) return false;
    const style = global.getComputedStyle ? global.getComputedStyle(element) : null;
    if (style && (style.display === "none" || style.visibility === "hidden")) return false;
    const rect = element.getBoundingClientRect ? element.getBoundingClientRect() : null;
    return !rect || rect.width > 1 || rect.height > 1;
  }

  //: Rank an element by distance from the viewport.  Band 0 is visible, band 1
  //: is inside the prefetch margin, band 2 is further away.  Within a band the
  //: caller keeps document order so reading continuity is preserved.
  function viewportPriority(rect, viewportHeight, margin) {
    const top = Number(rect && rect.top) || 0;
    const bottom = Number(rect && rect.bottom) || 0;
    const height = Math.max(1, Number(viewportHeight) || 800);
    const prefetch = margin == null ? 600 : Math.max(0, Number(margin) || 0);
    if (bottom >= 0 && top <= height) {
      return { band: 0, distance: 0 };
    }
    const distance = bottom < 0 ? -bottom : Math.max(0, top - height);
    if (bottom >= -prefetch && top <= height + prefetch) {
      return { band: 1, distance };
    }
    return { band: 2, distance };
  }

  //: Only ordinary web image URLs may be handed to the network layer.  data:
  //: URLs are handled separately and blob: URLs cannot be fetched across
  //: contexts.
  function isAllowedImageUrl(value) {
    try {
      const parsed = new URL(String(value));
      return parsed.protocol === "http:" || parsed.protocol === "https:";
    } catch (_) {
      return false;
    }
  }

  // --- Translation generation context for revision safety ---

  let _generationCounter = 0;

  /**
   * Create a new translation context bound to the current settings snapshot.
   * Every call increments the global generation counter so old contexts
   * become invalid when a new translation pass starts or settings change.
   */
  function createTranslationContext(settings) {
    const generation = ++_generationCounter;
    const snapshot = Object.freeze({
      sourceLang: settings.sourceLang,
      targetLang: settings.targetLang,
      displayMode: settings.displayMode,
      translateText: settings.translateText,
      translateImages: settings.translateImages,
      translateCanvas: settings.translateCanvas,
      translateSvg: settings.translateSvg,
    });
    let invalidated = false;
    return {
      get generation() { return generation; },
      get snapshot() { return snapshot; },
      get invalidated() { return invalidated; },
      invalidate() { invalidated = true; },
      isValid(currentSettings) {
        if (invalidated) return false;
        if (!currentSettings) return true;
        return (
          snapshot.sourceLang === currentSettings.sourceLang &&
          snapshot.targetLang === currentSettings.targetLang &&
          snapshot.displayMode === currentSettings.displayMode &&
          snapshot.translateText === currentSettings.translateText &&
          snapshot.translateImages === currentSettings.translateImages &&
          snapshot.translateCanvas === currentSettings.translateCanvas &&
          snapshot.translateSvg === currentSettings.translateSvg
        );
      },
    };
  }

  /** Invalidate all existing contexts by bumping the global counter. */
  function invalidateAllContexts() {
    _generationCounter++;
  }

  const SHARED = {
    DEFAULT_SETTINGS,
    getSettings,
    saveSettings,
    apiUrl,
    apiFetch,
    health,
    translateTexts,
    translateImage,
    fetchImageDataUrl,
    chunk,
    hashString,
    hasTranslatableChars,
    isVisible,
    isAllowedImageUrl,
    viewportPriority,
    createTranslationContext,
    invalidateAllContexts,
  };

  global.PageGlyphShared = SHARED;
  if (typeof module !== "undefined" && module.exports) module.exports = SHARED;
})(typeof globalThis !== "undefined" ? globalThis : this);
