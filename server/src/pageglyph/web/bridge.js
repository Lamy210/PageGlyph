/* PageGlyph web bridge: runs inside the proxied, sandboxed page.
 *
 * It never talks to the network for translation.  Requests go to the parent
 * shell with postMessage; the shell calls the local PageGlyph API and posts the
 * result back.  The sandbox gives this document an opaque origin, so third-party
 * scripts cannot read the shell's storage or cookies.
 */
(function () {
  "use strict";

  const CONFIG = window.__PAGEGLYPH__ || {};
  const NONCE = String(CONFIG.nonce || "");
  const SKIP_TAGS = new Set([
    "SCRIPT", "STYLE", "NOSCRIPT", "TEXTAREA", "INPUT", "SELECT", "OPTION",
    "CODE", "PRE", "KBD", "SAMP", "SVG", "CANVAS", "IFRAME", "VIDEO", "AUDIO",
    "HEAD", "TITLE", "META", "LINK",
  ]);
  injectStyles();

  const state = {
    settings: {
      translateText: true,
      translateImages: true,
      translateCanvas: true,
      translateSvg: true,
      displayMode: "replace",
      sourceLang: "auto",
      targetLang: "en",
      minImageSize: 100,
      autoDynamic: true,
      selectionTranslate: true,
    },
    originals: new Map(),
    images: new Map(),
    canvases: new Map(),
    svg: new Map(),
    injected: new Set(),
    active: false,
    running: false,
    cancelled: false,
    observer: null,
    scheduled: null,
    sequence: 0,
    runId: 0,
    pending: new Map(),
    translating: false,
    selection: { ui: null, bubble: null },
  };

  function injectStyles() {
    const style = document.createElement("style");
    style.dataset.pgIgnore = "1";
    style.textContent = `
      .pg-bilingual { color: inherit; opacity: 0.92; }
      .pg-bilingual-block {
        display: block;
        margin-top: 0.25em;
        padding-left: 0.55em;
        border-left: 3px solid rgba(47, 111, 94, 0.6);
      }
      .pg-bilingual-inline {
        display: inline;
        margin-left: 0.35em;
        font-style: italic;
      }
      .pg-select-ui { position: fixed; z-index: 2147483646; }
      .pg-select-button {
        font: 12px/1.3 system-ui, -apple-system, sans-serif;
        padding: 6px 11px;
        border: 0;
        border-radius: 8px;
        background: #2f6f5e;
        color: #fff;
        cursor: pointer;
        box-shadow: 0 6px 18px rgba(0, 0, 0, 0.24);
      }
      .pg-select-bubble {
        position: fixed;
        z-index: 2147483646;
        max-width: min(380px, calc(100vw - 24px));
        padding: 10px 30px 10px 12px;
        background: #fff;
        color: #1d2b27;
        border: 1px solid #d8ded9;
        border-radius: 10px;
        box-shadow: 0 10px 30px rgba(0, 0, 0, 0.25);
        font: 13px/1.55 system-ui, -apple-system, sans-serif;
      }
      .pg-select-text { white-space: pre-wrap; }
      .pg-select-close {
        position: absolute;
        top: 2px;
        right: 6px;
        border: 0;
        background: transparent;
        color: #66736e;
        font-size: 16px;
        line-height: 1;
        cursor: pointer;
      }
      @media (prefers-color-scheme: dark) {
        .pg-select-bubble { background: #1b2421; color: #e6ece9; border-color: #2b3733; }
        .pg-select-close { color: #9aa8a2; }
      }
    `;
    document.head.appendChild(style);
  }

  function send(message) {
    try {
      window.parent.postMessage({ ...message, nonce: NONCE }, "*");
    } catch (_) {
      /* parent gone */
    }
  }

  function status(stage, done, total, text) {
    send({ type: "pg-status", stage, done: done || 0, total: total || 0, text: text || "" });
  }

  function request(kind, payload, timeoutMs) {
    const requestId = `${NONCE}:${++state.sequence}`;
    return new Promise((resolve) => {
      state.pending.set(requestId, resolve);
      send({ type: kind, requestId, ...payload });
      window.setTimeout(() => {
        if (state.pending.delete(requestId)) resolve(null);
      }, timeoutMs || 120000);
    });
  }

  function resolveRequest(requestId, value) {
    const resolver = state.pending.get(requestId);
    if (resolver) {
      state.pending.delete(requestId);
      resolver(value);
    }
  }

  function tick() {
    return new Promise((resolve) => setTimeout(resolve, 0));
  }

  function stale(runId) {
    return state.cancelled || runId !== state.runId;
  }

  function chunk(items, size) {
    const out = [];
    for (let i = 0; i < items.length; i += size) out.push(items.slice(i, i + size));
    return out;
  }

  function isIgnored(element) {
    if (!element || !element.closest) return false;
    return Boolean(
      element.closest("[data-pg-ignore], .pg-bilingual, [translate='no'], .notranslate")
    );
  }

  function isVisible(element) {
    if (!element || !element.isConnected) return false;
    const style = window.getComputedStyle(element);
    if (style.display === "none" || style.visibility === "hidden") return false;
    const rect = element.getBoundingClientRect();
    return rect.width > 1 || rect.height > 1;
  }

  function hasText(text) {
    return /[\p{L}\p{N}]/u.test(String(text || ""));
  }

  function viewportRank(element) {
    let rect = { top: 0, bottom: 0 };
    try {
      rect = element.getBoundingClientRect();
    } catch (_) {
      /* detached */
    }
    const height = window.innerHeight || 800;
    const margin = 600;
    let band = 2;
    if (rect.bottom >= -margin && rect.top <= height + margin) {
      band = rect.bottom > 0 && rect.top < height ? 0 : 1;
    }
    const distance = rect.top > height ? rect.top - height : Math.max(0, -rect.bottom);
    return { band, distance };
  }

  function priorityEntries(entries) {
    return entries
      .map((entry, index) => {
        const parent = entry.node.parentElement || entry.node;
        return { ...entry, index, ...viewportRank(parent) };
      })
      .sort((a, b) => a.band - b.band || a.distance - b.distance || a.index - b.index);
  }

  function priorityElements(elements) {
    return elements
      .map((element, index) => ({ element, index, ...viewportRank(element) }))
      .sort((a, b) => a.band - b.band || a.distance - b.distance || a.index - b.index)
      .map((item) => item.element);
  }

  function textEntries(root) {
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
      acceptNode(node) {
        const raw = node.nodeValue || "";
        const trimmed = raw.trim();
        if (trimmed.length < 2 || trimmed.length > 4000) return NodeFilter.FILTER_REJECT;
        if (!hasText(trimmed)) return NodeFilter.FILTER_REJECT;
        const parent = node.parentElement;
        if (!parent || SKIP_TAGS.has(parent.tagName.toUpperCase())) return NodeFilter.FILTER_REJECT;
        if (isIgnored(parent)) return NodeFilter.FILTER_REJECT;
        if (!isVisible(parent)) return NodeFilter.FILTER_REJECT;
        return NodeFilter.FILTER_ACCEPT;
      },
    });
    const entries = [];
    let node;
    while ((node = walker.nextNode())) {
      if (state.originals.has(node) || state.svg.has(node)) continue;
      const raw = node.nodeValue || "";
      entries.push({
        node,
        text: raw.trim(),
        leading: raw.match(/^\s*/)[0],
        trailing: raw.match(/\s*$/)[0],
      });
    }
    return entries;
  }

  function removeSelectionUi() {
    if (state.selection.ui) {
      state.selection.ui.remove();
      state.selection.ui = null;
    }
    if (state.selection.bubble) {
      state.selection.bubble.remove();
      state.selection.bubble = null;
    }
  }

  function selectionAllowed(target) {
    if (!target || !target.closest) return true;
    if (target.closest(".pg-select-ui, .pg-select-bubble, [data-pg-ignore]")) return false;
    const tag = target.tagName ? target.tagName.toUpperCase() : "";
    if (["INPUT", "TEXTAREA", "SELECT"].includes(tag)) return false;
    return !target.isContentEditable;
  }

  function showSelectionUi() {
    if (!state.settings.selectionTranslate) return;
    if (state.selection.bubble) return;
    const selection = window.getSelection();
    if (!selection || selection.rangeCount === 0) {
      removeSelectionUi();
      return;
    }
    const text = selection.toString().trim();
    if (!text || text.length < 2 || text.length > 2000 || !hasText(text)) {
      removeSelectionUi();
      return;
    }
    const anchor = selection.anchorNode
      ? selection.anchorNode.parentElement || selection.anchorNode
      : null;
    if (!selectionAllowed(anchor)) return;
    const range = selection.getRangeAt(0);
    const rect = range.getBoundingClientRect();
    if (!rect || (rect.width === 0 && rect.height === 0)) {
      removeSelectionUi();
      return;
    }
    removeSelectionUi();
    const ui = document.createElement("div");
    ui.className = "pg-select-ui";
    ui.dataset.pgIgnore = "1";
    const button = document.createElement("button");
    button.type = "button";
    button.className = "pg-select-button";
    button.textContent = "Translate";
    button.setAttribute("aria-label", "Translate selection");
    button.addEventListener("click", (event) => {
      event.preventDefault();
      event.stopPropagation();
      translateSelection(text, rect);
    });
    ui.appendChild(button);
    document.body.appendChild(ui);
    const top = rect.bottom + 46 < window.innerHeight ? rect.bottom + 6 : Math.max(8, rect.top - 40);
    ui.style.top = `${Math.min(window.innerHeight - 40, Math.max(8, top))}px`;
    ui.style.left = `${Math.min(window.innerWidth - 110, Math.max(8, rect.left))}px`;
    state.selection.ui = ui;
  }

  async function translateSelection(text, rect) {
    removeSelectionUi();
    if (!state.settings.selectionTranslate) return;
    const bubble = document.createElement("div");
    bubble.className = "pg-select-bubble";
    bubble.dataset.pgIgnore = "1";
    bubble.setAttribute("role", "status");
    bubble.setAttribute("aria-live", "polite");
    const content = document.createElement("div");
    content.className = "pg-select-text";
    content.textContent = "Translating…";
    const close = document.createElement("button");
    close.type = "button";
    close.className = "pg-select-close";
    close.textContent = "×";
    close.setAttribute("aria-label", "Close translation");
    close.addEventListener("click", (event) => {
      event.preventDefault();
      event.stopPropagation();
      removeSelectionUi();
    });
    bubble.append(content, close);
    document.body.appendChild(bubble);
    const top = rect.bottom + 150 < window.innerHeight ? rect.bottom + 6 : Math.max(8, rect.top - 150);
    bubble.style.top = `${Math.min(window.innerHeight - 60, Math.max(8, top))}px`;
    bubble.style.left = `${Math.min(window.innerWidth - 380, Math.max(8, rect.left))}px`;
    state.selection.bubble = bubble;
    const translations = await request("pg-request-text", {
      texts: [text],
      sourceLang: state.settings.sourceLang,
      targetLang: state.settings.targetLang,
    });
    if (!bubble.isConnected) return;
    content.textContent =
      translations && translations[0] ? translations[0] : "Translation unavailable";
  }

  function applyText(entry, translation) {
    if (!translation || translation === entry.text) return;
    if (state.originals.has(entry.node)) return;
    state.originals.set(entry.node, entry.node.nodeValue);
    if (state.settings.displayMode === "bilingual") {
      const span = document.createElement("span");
      const display = window.getComputedStyle(entry.node.parentElement).display;
      const block = /^(block|list-item|table-cell|flow-root|flex|grid)$/.test(display);
      span.className = block
        ? "pg-bilingual pg-bilingual-block"
        : "pg-bilingual pg-bilingual-inline";
      span.dataset.pgIgnore = "1";
      span.textContent = translation;
      entry.node.parentNode.insertBefore(span, entry.node.nextSibling);
      state.injected.add(span);
    } else {
      entry.node.nodeValue = entry.leading + translation + entry.trailing;
    }
  }

  async function translateTextEntries(entries, runId = state.runId) {
    let done = 0;
    for (const batch of chunk(entries, 24)) {
      if (stale(runId)) break;
      status("translate", done, entries.length);
      const translations = await request("pg-request-text", {
        texts: batch.map((entry) => entry.text),
        sourceLang: state.settings.sourceLang,
        targetLang: state.settings.targetLang,
      });
      if (stale(runId)) break;
      if (!translations) continue;
      batch.forEach((entry, index) => {
        const translation = translations[index];
        if (translation) {
          applyText(entry, translation);
          done++;
        }
      });
      status("translate", done, entries.length);
      await tick();
    }
    return done;
  }

  async function translateImages(root, runId = state.runId) {
    if (!state.settings.translateImages) return 0;
    const images = priorityElements(
      Array.from(root.querySelectorAll ? root.querySelectorAll("img") : [])
    );
    let done = 0;
    let processed = 0;
    for (const img of images) {
      if (stale(runId)) break;
      processed += 1;
      status("images", processed - 1, images.length);
      if (img.dataset.pgImage === "1" || isIgnored(img)) continue;
      if (!img.complete || !img.naturalWidth || !img.naturalHeight) continue;
      if (img.naturalWidth < state.settings.minImageSize || img.naturalHeight < state.settings.minImageSize) continue;
      const url = img.currentSrc || img.src;
      if (!url || url.startsWith("data:image/svg")) continue;
      const result = await request("pg-request-image", {
        url: url.startsWith("data:") ? "" : url,
        dataUrl: url.startsWith("data:") ? url : "",
        sourceLang: state.settings.sourceLang,
        targetLang: state.settings.targetLang,
      }, 180000);
      if (stale(runId)) break;
      if (!result || !result.image) continue;
      state.images.set(img, {
        src: img.getAttribute("src"),
        srcset: img.getAttribute("srcset"),
        sizes: img.getAttribute("sizes"),
      });
      img.removeAttribute("srcset");
      img.removeAttribute("sizes");
      img.src = `data:${result.mediaType || "image/jpeg"};base64,${result.image}`;
      img.dataset.pgImage = "1";
      img.dataset.pgIgnore = "1";
      done++;
      status("images", processed, images.length);
      await tick();
    }
    return done;
  }

  async function translateBackgrounds(root, runId = state.runId) {
    if (!state.settings.translateImages) return 0;
    const nodes = root.querySelectorAll ? Array.from(root.querySelectorAll("*")).slice(0, 800) : [];
    const candidates = [];
    for (const element of nodes) {
      if (candidates.length >= 200) break;
      if (element.dataset.pgBackground === "1" || isIgnored(element) || !isVisible(element)) continue;
      const rect = element.getBoundingClientRect();
      if (rect.width < 48 || rect.height < 32) continue;
      const background = window.getComputedStyle(element).backgroundImage || "";
      if (!background || background === "none" || !background.includes("url(")) continue;
      candidates.push(element);
    }
    let done = 0;
    let processed = 0;
    for (const element of candidates) {
      if (stale(runId)) break;
      processed += 1;
      status("backgrounds", processed - 1, candidates.length);
      const background = window.getComputedStyle(element).backgroundImage || "";
      const match = background.match(/url\(["']?([^"')]+)["']?\)/i);
      if (!match) continue;
      let url = match[1];
      try {
        url = new URL(url, document.baseURI).href;
      } catch (_) {
        continue;
      }
      if (url.startsWith("data:")) continue;
      const result = await request("pg-request-image", {
        url,
        dataUrl: "",
        sourceLang: state.settings.sourceLang,
        targetLang: state.settings.targetLang,
      }, 180000);
      if (stale(runId)) break;
      if (!result || !result.image) continue;
      state.images.set(element, { background: element.getAttribute("style") });
      element.style.backgroundImage = `url("data:${result.mediaType || "image/jpeg"};base64,${result.image}")`;
      element.dataset.pgBackground = "1";
      element.dataset.pgIgnore = "1";
      done++;
      status("backgrounds", processed, candidates.length);
      await tick();
    }
    return done;
  }

  async function translateCanvases(root, runId = state.runId) {
    if (!state.settings.translateCanvas) return 0;
    const canvases = priorityElements(
      Array.from(root.querySelectorAll ? root.querySelectorAll("canvas") : [])
    );
    let done = 0;
    let processed = 0;
    for (const canvas of canvases) {
      if (stale(runId)) break;
      processed += 1;
      status("canvas", processed - 1, canvases.length);
      if (canvas.dataset.pgCanvas === "1" || canvas.width < 80 || canvas.height < 60) continue;
      let dataUrl;
      try {
        dataUrl = canvas.toDataURL("image/png");
      } catch (_) {
        continue;
      }
      const result = await request("pg-request-image", {
        url: "",
        dataUrl,
        sourceLang: state.settings.sourceLang,
        targetLang: state.settings.targetLang,
      }, 180000);
      if (stale(runId)) break;
      if (!result || !result.image) continue;
      const original = dataUrl;
      const image = new Image();
      image.onload = () => {
        const context = canvas.getContext("2d");
        if (!context) return;
        context.clearRect(0, 0, canvas.width, canvas.height);
        context.drawImage(image, 0, 0, canvas.width, canvas.height);
      };
      image.src = `data:${result.mediaType || "image/png"};base64,${result.image}`;
      state.canvases.set(canvas, original);
      canvas.dataset.pgCanvas = "1";
      done++;
      status("canvas", processed, canvases.length);
    }
    return done;
  }

  async function translateSvg(root, runId = state.runId) {
    if (!state.settings.translateSvg) return 0;
    const nodes = root.querySelectorAll ? Array.from(root.querySelectorAll("svg text")) : [];
    const entries = [];
    for (const node of nodes) {
      if (state.svg.has(node) || isIgnored(node)) continue;
      const raw = node.textContent || "";
      if (raw.trim().length < 2) continue;
      entries.push({ node, text: raw.trim() });
    }
    let done = 0;
    for (const batch of chunk(entries, 24)) {
      if (stale(runId)) break;
      status("translate", done, entries.length);
      const translations = await request("pg-request-text", {
        texts: batch.map((entry) => entry.text),
        sourceLang: state.settings.sourceLang,
        targetLang: state.settings.targetLang,
      });
      if (stale(runId)) break;
      if (!translations) continue;
      batch.forEach((entry, index) => {
        const translation = translations[index];
        if (translation && translation !== entry.text) {
          state.svg.set(entry.node, entry.node.textContent);
          entry.node.textContent = translation;
          done++;
        }
      });
      status("svg", done, entries.length);
      await tick();
    }
    return done;
  }

  async function translatePage() {
    removeSelectionUi();
    const runId = ++state.runId;
    state.running = true;
    state.cancelled = false;
    state.active = true;
    status("starting");
    let textCount = 0;
    let imageCount = 0;
    try {
      if (state.settings.translateText) {
        textCount = await translateTextEntries(
          priorityEntries(textEntries(document.body)),
          runId
        );
      }
      if (!stale(runId)) imageCount += await translateImages(document.body, runId);
      if (!stale(runId)) imageCount += await translateBackgrounds(document.body, runId);
      if (!stale(runId)) await translateCanvases(document.body, runId);
      if (!stale(runId)) await translateSvg(document.body, runId);
      if (stale(runId)) return;
      status("done", textCount + imageCount, textCount + imageCount);
      send({ type: "pg-finished", texts: textCount, images: imageCount, cancelled: state.cancelled });
      startObserver();
    } catch (error) {
      if (!stale(runId)) status("error", 0, 0, String(error.message || error));
    } finally {
      if (runId === state.runId) state.running = false;
    }
  }

  function revertPage() {
    removeSelectionUi();
    state.runId += 1;
    state.cancelled = true;
    for (const [node, original] of state.originals) {
      if (node.isConnected) node.nodeValue = original;
    }
    state.originals.clear();
    for (const [node, original] of state.svg) {
      if (node.isConnected) node.textContent = original;
    }
    state.svg.clear();
    for (const [element, original] of state.images) {
      if (!element.isConnected) continue;
      if (Object.prototype.hasOwnProperty.call(original, "background")) {
        if (original.background === null) element.removeAttribute("style");
        else element.setAttribute("style", original.background);
      } else {
        if (original.src !== null) element.setAttribute("src", original.src);
        if (original.srcset !== null) element.setAttribute("srcset", original.srcset);
        if (original.sizes !== null) element.setAttribute("sizes", original.sizes);
        delete element.dataset.pgImage;
      }
      delete element.dataset.pgIgnore;
      delete element.dataset.pgBackground;
    }
    state.images.clear();
    for (const [canvas, original] of state.canvases) {
      if (!canvas.isConnected) continue;
      const image = new Image();
      image.onload = () => {
        const context = canvas.getContext("2d");
        if (!context) return;
        context.clearRect(0, 0, canvas.width, canvas.height);
        context.drawImage(image, 0, 0, canvas.width, canvas.height);
      };
      image.src = original;
      delete canvas.dataset.pgCanvas;
    }
    state.canvases.clear();
    for (const span of state.injected) span.remove();
    state.injected.clear();
    state.active = false;
    if (state.observer) {
      state.observer.disconnect();
      state.observer = null;
    }
    status("original");
    send({ type: "pg-reverted" });
  }

  function startObserver() {
    if (state.observer || !state.settings.autoDynamic) return;
    state.observer = new MutationObserver((mutations) => {
      if (!state.active || state.running || state.cancelled) return;
      let relevant = false;
      for (const mutation of mutations) {
        if (mutation.target && mutation.target.closest &&
            mutation.target.closest("[data-pg-ignore], .pg-bilingual")) continue;
        for (const node of mutation.addedNodes) {
          if (node.nodeType === Node.ELEMENT_NODE && node.closest && node.closest("[data-pg-ignore]")) continue;
          relevant = true;
        }
      }
      if (!relevant) return;
      clearTimeout(state.scheduled);
      state.scheduled = setTimeout(async () => {
        if (state.running || !state.active) return;
        state.running = true;
        try {
          await translateTextEntries(priorityEntries(textEntries(document.body)));
          if (state.settings.translateImages) await translateImages(document.body);
        } catch (_) {
          /* transient nodes */
        } finally {
          state.running = false;
        }
      }, 900);
    });
    state.observer.observe(document.body, { childList: true, subtree: true });
  }

  // Keep the shell URL bar in sync with same-document navigation.
  for (const method of ["pushState", "replaceState"]) {
    const original = history[method];
    history[method] = function (data, title, url) {
      const result = original.apply(this, arguments);
      if (url) {
        try {
          send({ type: "pg-location", url: new URL(url, document.baseURI).href });
        } catch (_) {
          /* ignore */
        }
      }
      return result;
    };
  }
  window.addEventListener("popstate", () => {
    send({ type: "pg-location", url: document.baseURI });
  });

  // Route link clicks through the shell so the proxy stays in control.
  document.addEventListener(
    "click",
    (event) => {
      if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey) return;
      const anchor = event.target && event.target.closest ? event.target.closest("a[href]") : null;
      if (!anchor) return;
      const href = anchor.href;
      if (!href || href.startsWith("javascript:") || href.startsWith("#")) return;
      let parsed;
      try {
        parsed = new URL(href);
      } catch (_) {
        return;
      }
      if (parsed.origin === location.origin && href.includes("/web/proxy")) return;
      event.preventDefault();
      send({ type: "pg-navigate", url: href });
    },
    true
  );

  window.addEventListener("message", (event) => {
    if (event.source !== window.parent) return;
    const message = event.data;
    if (!message || message.nonce !== NONCE) return;
    if (message.type === "pg-configure") {
      state.settings = { ...state.settings, ...(message.settings || {}) };
      if (!state.settings.selectionTranslate) removeSelectionUi();
      send({ type: "pg-configured" });
      return;
    }
    if (message.type === "pg-translate") {
      translatePage();
      return;
    }
    if (message.type === "pg-revert") {
      revertPage();
      return;
    }
    if (message.type === "pg-cancel") {
      state.cancelled = true;
      status("cancelled");
      return;
    }
    if (message.type === "pg-text-result") {
      resolveRequest(message.requestId, message.translations || null);
      return;
    }
    if (message.type === "pg-image-result") {
      resolveRequest(message.requestId, message.result || null);
      return;
    }
    if (message.type === "pg-request-error") {
      resolveRequest(message.requestId, null);
      status("error", 0, 0, message.error || "");
    }
  });

  document.addEventListener("mouseup", () => window.setTimeout(showSelectionUi, 10), true);
  document.addEventListener(
    "keydown",
    (event) => {
      if (event.key === "Escape") removeSelectionUi();
    },
    true
  );
  document.addEventListener(
    "keyup",
    (event) => {
      if (event.key === "Shift" || event.shiftKey) {
        window.setTimeout(showSelectionUi, 10);
      }
    },
    true
  );
  document.addEventListener(
    "mousedown",
    (event) => {
      if (!event.target.closest || !event.target.closest(".pg-select-ui, .pg-select-bubble")) {
        removeSelectionUi();
      }
    },
    true
  );
  window.addEventListener("scroll", removeSelectionUi, { passive: true });

  send({
    type: "pg-ready",
    url: document.baseURI,
    lang: document.documentElement.lang || "",
  });
})();
