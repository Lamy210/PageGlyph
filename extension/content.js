/* PageGlyph content script: reversible page text, image, canvas and SVG translation. */
(function () {
  "use strict";
  const S = globalThis.PageGlyphShared;
  if (!S) return;

  const SKIP_TAGS = new Set([
    "SCRIPT",
    "STYLE",
    "NOSCRIPT",
    "TEXTAREA",
    "INPUT",
    "SELECT",
    "OPTION",
    "CODE",
    "PRE",
    "KBD",
    "SAMP",
    "SVG",
    "CANVAS",
    "IFRAME",
    "VIDEO",
    "AUDIO",
    "HEAD",
    "TITLE",
    "META",
    "LINK",
  ]);
  const BLOCK_TAGS = new Set([
    "P",
    "LI",
    "H1",
    "H2",
    "H3",
    "H4",
    "H5",
    "H6",
    "TD",
    "TH",
    "DIV",
    "SECTION",
    "ARTICLE",
    "ASIDE",
    "BLOCKQUOTE",
    "FIGCAPTION",
    "BUTTON",
    "LABEL",
    "A",
    "SPAN",
    "DT",
    "DD",
    "SUMMARY",
    "CAPTION",
  ]);

  const state = {
    settings: null,
    originals: new Map(), // Text -> original value
    images: new Map(), // img -> {src, srcset, sizes}
    svg: new Map(), // Text -> original
    overlays: [],
    injected: new Set(),
    active: false,
    running: false,
    scheduled: null,
    observer: null,
    lazyObserver: null,
    toasts: [],
    /** @type {ReturnType<S.createTranslationContext>|null} Current translation context for generation safety. */
    ctx: null,
  };

  function send(message) {
    return new Promise((resolve) => {
      try {
        chrome.runtime.sendMessage(message, (response) => {
          if (chrome.runtime.lastError) {
            resolve({ ok: false, error: chrome.runtime.lastError.message });
          } else {
            resolve(response || { ok: false, error: "no response" });
          }
        });
      } catch (error) {
        resolve({ ok: false, error: String(error) });
      }
    });
  }

  function isIgnored(element) {
    if (!element || !element.closest) return true;
    if (element.closest("[data-pg-ignore], .pg-bilingual, .pg-canvas-overlay, [translate=no], .notranslate")) {
      return true;
    }
    if (element.isContentEditable) return true;
    return false;
  }

  function looksLikeTarget(text, target) {
    if (!text) return true;
    if (target === "en" && /[A-Za-z]/.test(text) && !/[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]/.test(text)) {
      return true;
    }
    if (target === "ja" && /[\u3040-\u30ff]/.test(text)) return true;
    if (target === "zh" && /[\u4e00-\u9fff]/.test(text) && !/[\u3040-\u30ff]/.test(text)) return true;
    if (target === "ko" && /[\uac00-\ud7af]/.test(text)) return true;
    return false;
  }

  function textEntries(root) {
    const walker = document.createTreeWalker(
      root,
      NodeFilter.SHOW_TEXT,
      {
        acceptNode(node) {
          const raw = node.nodeValue || "";
          if (!raw.trim() || raw.trim().length < 2) return NodeFilter.FILTER_REJECT;
          if (raw.trim().length > 4000) return NodeFilter.FILTER_REJECT;
          // \w is ASCII-only; use Unicode properties so Japanese/Chinese/
          // Korean text is not rejected as "punctuation/numbers".
          if (!S.hasTranslatableChars(raw.trim())) return NodeFilter.FILTER_REJECT;
          const parent = node.parentElement;
          if (!parent || SKIP_TAGS.has(parent.tagName.toUpperCase())) return NodeFilter.FILTER_REJECT;
          if (isIgnored(parent)) return NodeFilter.FILTER_REJECT;
          const block = parent.closest("p,li,h1,h2,h3,h4,h5,h6,td,th,div,section,article,aside,blockquote,figcaption,button,label,a,span,dt,dd,summary,caption");
          if (!block) return NodeFilter.FILTER_REJECT;
          if (!S.isVisible(block)) return NodeFilter.FILTER_REJECT;
          return NodeFilter.FILTER_ACCEPT;
        },
      },
      false
    );
    const entries = [];
    let node;
    while ((node = walker.nextNode())) {
      if (state.originals.has(node) || state.svg.has(node)) continue;
      const raw = node.nodeValue || "";
      const leading = raw.match(/^\s*/)[0];
      const trailing = raw.match(/\s*$/)[0];
      entries.push({ node, text: raw.trim(), leading, trailing });
    }
    return entries;
  }

  function priorityOf(element) {
    const rect = element && element.getBoundingClientRect ? element.getBoundingClientRect() : null;
    return S.viewportPriority(rect, window.innerHeight || 800, 600);
  }

  //: Visible entries first, then the 600 px prefetch band, then the rest.
  //: Stable index order keeps document order inside each band.
  function priorityEntries(entries) {
    return entries
      .map((entry, index) => {
        const rank = priorityOf(entry.node.parentElement || entry.node);
        return { ...entry, band: rank.band, distance: rank.distance, index };
      })
      .sort((a, b) => a.band - b.band || a.distance - b.distance || a.index - b.index);
  }

  function priorityElements(elements) {
    return elements
      .map((element, index) => ({ element, index, ...priorityOf(element) }))
      .sort((a, b) => a.band - b.band || a.distance - b.distance || a.index - b.index)
      .map((item) => item.element);
  }

  function applyText(entry, translation) {
    // Generation guard: discard stale results from a previous translation pass
    if (state.ctx && !state.ctx.isValid(state.settings)) return;
    // Node connectivity guard: skip if node was removed while API was in flight
    if (!entry.node.isConnected) return;
    if (!translation || translation === entry.text) return;
    if (state.originals.has(entry.node)) return;
    if (looksLikeTarget(entry.text, state.settings.targetLang) && translation === entry.text) return;
    state.originals.set(entry.node, entry.node.nodeValue);
    if (state.settings.displayMode === "bilingual") {
      const span = document.createElement("span");
      span.className = "pg-bilingual";
      span.dataset.pgIgnore = "1";
      span.textContent = ` ${translation}`;
      entry.node.parentNode.insertBefore(span, entry.node.nextSibling);
      state.injected.add(span);
    } else {
      entry.node.nodeValue = entry.leading + translation + entry.trailing;
      if (entry.node.parentElement) entry.node.parentElement.dataset.pgTranslated = "1";
    }
  }

  async function translateTextEntries(entries) {
    if (!entries.length) return 0;
    const ctx = state.ctx; // capture context at start
    let done = 0;
    for (const batch of S.chunk(entries, 30)) {
      // Pre-await guard: stop processing if context was invalidated
      if (ctx && !ctx.isValid(state.settings)) break;
      const response = await send({
        type: "PG_TRANSLATE_TEXT",
        texts: batch.map((entry) => entry.text),
        sourceLang: state.settings.sourceLang,
        targetLang: state.settings.targetLang,
      });
      // Post-await guard: discard stale results after async boundary
      if (ctx && !ctx.isValid(state.settings)) break;
      if (!response.ok) throw new Error(response.error || "translation failed");
      batch.forEach((entry, index) => {
        const translation = response.translations[index];
        if (translation) {
          applyText(entry, translation);
          done++;
        }
      });
      await new Promise((resolve) => setTimeout(resolve, 0));
    }
    return done;
  }

  async function translateImages(root) {
    if (!state.settings.translateImages) return 0;
    const ctx = state.ctx;
    const images = priorityElements(
      Array.from(root.querySelectorAll ? root.querySelectorAll("img") : [])
    );
    let done = 0;
    for (const img of images) {
      if (ctx && !ctx.isValid(state.settings)) break;
      if (img.dataset.pgImage === "1" || isIgnored(img)) continue;
      if (!img.complete || !img.naturalWidth || !img.naturalHeight) continue;
      if (img.naturalWidth < state.settings.minImageSize || img.naturalHeight < state.settings.minImageSize) continue;
      const url = img.currentSrc || img.src;
      if (!url || url.startsWith("data:image/svg")) continue;
      try {
        const dataUrl = await imageAsDataUrl(img, url);
        if (ctx && !ctx.isValid(state.settings)) break;
        const response = await send({
          type: "PG_TRANSLATE_IMAGE",
          dataUrl,
          sourceLang: state.settings.sourceLang,
          targetLang: state.settings.targetLang,
        });
        if (ctx && !ctx.isValid(state.settings)) break;
        if (!response.ok || !response.result || !response.result.image) continue;
        state.images.set(img, { src: img.getAttribute("src"), srcset: img.getAttribute("srcset"), sizes: img.getAttribute("sizes") });
        img.removeAttribute("srcset");
        img.removeAttribute("sizes");
        img.src = `data:${response.result.mediaType || "image/jpeg"};base64,${response.result.image}`;
        img.dataset.pgImage = "1";
        img.dataset.pgIgnore = "1";
        done++;
      } catch (error) {
        console.debug("PageGlyph image skipped", error);
      }
      await new Promise((resolve) => setTimeout(resolve, 0));
    }
    return done;
  }

  async function imageAsDataUrl(img, url) {
    if (url.startsWith("data:")) return url;
    try {
      const canvas = document.createElement("canvas");
      canvas.width = img.naturalWidth;
      canvas.height = img.naturalHeight;
      const context = canvas.getContext("2d");
      context.drawImage(img, 0, 0);
      return canvas.toDataURL("image/png");
    } catch (_) {
      const response = await send({ type: "PG_FETCH_IMAGE", url });
      if (!response.ok) throw new Error(response.error || "cannot read image");
      return response.dataUrl;
    }
  }

  async function translateBackgrounds(root) {
    if (!state.settings.translateImages) return 0;
    const ctx = state.ctx;
    // Inline styles AND stylesheet/computed backgrounds.  Cap the scan so a
    // huge page does not freeze; visible elements with a real background image
    // are the ones users can actually see.
    const nodes = root.querySelectorAll ? Array.from(root.querySelectorAll("*")).slice(0, 1000) : [];
    const candidates = [];
    for (const element of nodes) {
      if (candidates.length >= 300) break;
      if (element.dataset.pgBackground === "1" || isIgnored(element)) continue;
      if (!S.isVisible(element)) continue;
      const rect = element.getBoundingClientRect();
      if (rect.width < 48 || rect.height < 32) continue;
      const background = getComputedStyle(element).backgroundImage || "";
      if (!background || background === "none" || !background.includes("url(")) continue;
      candidates.push(element);
    }
    let done = 0;
    for (const element of candidates) {
      if (ctx && !ctx.isValid(state.settings)) break;
      const background = getComputedStyle(element).backgroundImage || "";
      const match = background.match(/url\(["']?([^"')]+)["']?\)/i);
      if (!match) continue;
      let url = match[1];
      try {
        url = new URL(url, location.href).href;
      } catch (_) {
        continue;
      }
      if (url.startsWith("data:")) continue;
      try {
        const response = await send({ type: "PG_FETCH_IMAGE", url });
        if (!response.ok) continue;
        if (ctx && !ctx.isValid(state.settings)) break;
        const translated = await send({
          type: "PG_TRANSLATE_IMAGE",
          dataUrl: response.dataUrl,
          sourceLang: state.settings.sourceLang,
          targetLang: state.settings.targetLang,
        });
        if (ctx && !ctx.isValid(state.settings)) break;
        if (!translated.ok || !translated.result.image) continue;
        state.images.set(element, { background: element.getAttribute("style") });
        element.style.backgroundImage = `url("data:${translated.result.mediaType || "image/jpeg"};base64,${translated.result.image}")`;
        element.dataset.pgBackground = "1";
        element.dataset.pgIgnore = "1";
        done++;
      } catch (error) {
        console.debug("PageGlyph background skipped", error);
      }
      await new Promise((resolve) => setTimeout(resolve, 0));
    }
    return done;
  }

  async function translateCanvases(root) {
    if (!state.settings.translateCanvas) return 0;
    const ctx = state.ctx;
    const canvases = Array.from(root.querySelectorAll ? root.querySelectorAll("canvas") : []);
    let done = 0;
    for (const canvas of canvases) {
      if (ctx && !ctx.isValid(state.settings)) break;
      if (canvas.dataset.pgCanvas === "1" || canvas.width < 80 || canvas.height < 60) continue;
      let dataUrl;
      try {
        dataUrl = canvas.toDataURL("image/png");
      } catch (error) {
        toast("This canvas is protected by cross-origin content; it was left unchanged.", true);
        continue;
      }
      const response = await send({
        type: "PG_TRANSLATE_IMAGE",
        dataUrl,
        sourceLang: state.settings.sourceLang,
        targetLang: state.settings.targetLang,
      });
      if (ctx && !ctx.isValid(state.settings)) break;
      if (!response.ok || !response.result.image) continue;
      const overlay = document.createElement("img");
      overlay.className = "pg-canvas-overlay";
      overlay.dataset.pgIgnore = "1";
      overlay.alt = "PageGlyph translated canvas";
      overlay.src = `data:${response.result.mediaType || "image/jpeg"};base64,${response.result.image}`;
      const parent = canvas.parentElement || document.body;
      const parentPosition = parent.style.position;
      if (getComputedStyle(parent).position === "static") parent.style.position = "relative";
      Object.assign(overlay.style, {
        position: "absolute",
        left: `${canvas.offsetLeft}px`,
        top: `${canvas.offsetTop}px`,
        width: `${canvas.offsetWidth}px`,
        height: `${canvas.offsetHeight}px`,
        zIndex: "2147483000",
        pointerEvents: "none",
      });
      parent.appendChild(overlay);
      const resize = () => {
        overlay.style.left = `${canvas.offsetLeft}px`;
        overlay.style.top = `${canvas.offsetTop}px`;
        overlay.style.width = `${canvas.offsetWidth}px`;
        overlay.style.height = `${canvas.offsetHeight}px`;
      };
      const observer = new ResizeObserver(resize);
      observer.observe(canvas);
      window.addEventListener("resize", resize, { passive: true });
      state.overlays.push({ overlay, parent, parentPosition, observer, resize });
      canvas.dataset.pgCanvas = "1";
      done++;
    }
    return done;
  }

  async function translateSvg(root) {
    if (!state.settings.translateSvg) return 0;
    const ctx = state.ctx;
    const nodes = [];
    const svgs = root.querySelectorAll ? root.querySelectorAll("svg") : [];
    for (const svg of svgs) {
      const walker = document.createTreeWalker(svg, NodeFilter.SHOW_TEXT, null);
      let node;
      while ((node = walker.nextNode())) {
        const text = (node.nodeValue || "").trim();
        if (text.length < 2 || state.svg.has(node)) continue;
        nodes.push({ node, text, leading: "", trailing: "" });
      }
    }
    let done = 0;
    for (const batch of S.chunk(nodes, 30)) {
      if (ctx && !ctx.isValid(state.settings)) break;
      const response = await send({
        type: "PG_TRANSLATE_TEXT",
        texts: batch.map((entry) => entry.text),
        sourceLang: state.settings.sourceLang,
        targetLang: state.settings.targetLang,
      });
      if (ctx && !ctx.isValid(state.settings)) break;
      if (!response.ok) continue;
      batch.forEach((entry, index) => {
        const translation = response.translations[index];
        if (translation && translation !== entry.text) {
          // Guard: verify node still connected before mutating
          if (!entry.node.isConnected) return;
          state.svg.set(entry.node, entry.node.nodeValue);
          entry.node.nodeValue = translation;
          done++;
        }
      });
    }
    return done;
  }

  function observeLazyText(entries) {
    if (!entries.length) return;
    if (state.lazyObserver) state.lazyObserver.disconnect();
    const byBlock = new Map();
    for (const entry of entries) {
      const block = entry.node.parentElement;
      if (!block) continue;
      if (!byBlock.has(block)) byBlock.set(block, []);
      byBlock.get(block).push(entry);
    }
    state.lazyObserver = new IntersectionObserver(
      (records) => {
        const pending = [];
        for (const record of records) {
          if (!record.isIntersecting) continue;
          const list = byBlock.get(record.target) || [];
          for (const entry of list) {
            if (!state.originals.has(entry.node)) pending.push(entry);
          }
          byBlock.delete(record.target);
          state.lazyObserver.unobserve(record.target);
        }
        if (pending.length) {
          // Generation guard: only translate if context is still valid
          if (!state.ctx || state.ctx.isValid(state.settings)) {
            translateTextEntries(priorityEntries(pending)).catch(() => {});
          }
        }
      },
      { root: null, rootMargin: "600px 0px", threshold: 0.01 }
    );
    for (const block of byBlock.keys()) state.lazyObserver.observe(block);
  }

  async function translatePage() {
    if (state.running) return;
    state.running = true;
    // Invalidate any previous context so stale in-flight responses are discarded
    if (state.ctx) state.ctx.invalidate();
    state.settings = await S.getSettings();
    // Create a fresh generation context bound to current settings
    state.ctx = S.createTranslationContext(state.settings);
    state.active = true;
    toast("PageGlyph is translating this page…");
    let textCount = 0;
    let imageCount = 0;
    try {
      if (state.settings.translateText) {
        const entries = priorityEntries(textEntries(document.body));
        const near = entries.filter((entry) => entry.band <= 1);
        const far = entries.filter((entry) => entry.band > 1);
        textCount = await translateTextEntries(near);
        if (far.length) {
          if (state.settings.lazyTranslate) observeLazyText(far);
          else textCount += await translateTextEntries(far);
        }
      }
      imageCount += await translateImages(document.body);
      imageCount += await translateBackgrounds(document.body);
      await translateCanvases(document.body);
      await translateSvg(document.body);
      toast(`PageGlyph: ${textCount} text blocks, ${imageCount} images translated.`);
      // Generation guard: do not set badge or start observer if context was
      // invalidated during translation (e.g. user disabled mid-flight).
      if (state.ctx && state.ctx.isValid(state.settings)) {
        await send({ type: "PG_SET_BADGE", text: String(textCount + imageCount) });
        startObserver();
      }
    } catch (error) {
      toast(`PageGlyph error: ${error.message || error}`, true);
    } finally {
      state.running = false;
    }
  }

  function revertPage() {
    // Invalidate the current translation generation so any in-flight
    // responses are discarded before they can re-apply after revert.
    if (state.ctx) {
      state.ctx.invalidate();
      state.ctx = null;
    }
    // Conditional text restoration: only revert if the site hasn't changed
    // the node value since we translated it. If the current value differs from
    // what we set, the site updated it and we must not overwrite their change.
    for (const [node, original] of state.originals) {
      if (!node.isConnected) continue;
      const currentValue = node.nodeValue || "";
      // If the node still holds our translated value (not the original),
      // it's safe to restore. If the site changed it, leave it alone.
      if (currentValue !== original) {
        // Check if the current value looks like it might be our translation
        // (i.e., it's not the original). Only restore if we're confident
        // the site hasn't overwritten our work with new content.
        // Simple heuristic: if the node has our pg-translated marker, restore.
        if (node.parentElement && node.parentElement.dataset.pgTranslated === "1") {
          node.nodeValue = original;
        }
        // For bilingual mode, the original text node is untouched; spans are cleaned below.
      } else {
        // Value already matches original (e.g., site reverted it), just clean up
        node.nodeValue = original;
      }
    }
    state.originals.clear();
    for (const [node, original] of state.svg) {
      if (!node.isConnected) continue;
      // Same conditional logic for SVG text nodes
      const currentValue = node.nodeValue || "";
      if (currentValue === original || (node.parentElement && node.parentElement.closest("svg"))) {
        node.nodeValue = original;
      }
    }
    state.svg.clear();
    for (const [img, original] of state.images) {
      if (!img.isConnected) continue;
      if (Object.prototype.hasOwnProperty.call(original, "background")) {
        // Conditional: only restore background if site hasn't changed the style
        const currentStyle = img.getAttribute("style");
        const ourBgMarker = 'data:image/'; // Our translated images use data URIs
        if (currentStyle && currentStyle.includes(ourBgMarker)) {
          // Our translated background is still present, safe to restore
          if (original.background === null) img.removeAttribute("style");
          else img.setAttribute("style", original.background);
        }
        // If site changed the background, don't overwrite their change
      } else {
        // Conditional: only restore src/srcset/sizes if our translated data URI is still present
        const currentSrc = img.getAttribute("src") || "";
        if (currentSrc.startsWith("data:")) {
          // Our translated image is still in place, safe to restore originals
          if (original.src !== null) img.setAttribute("src", original.src);
          else img.removeAttribute("src");
          if (original.srcset !== null) img.setAttribute("srcset", original.srcset);
          else img.removeAttribute("srcset");
          if (original.sizes !== null) img.setAttribute("sizes", original.sizes);
          else img.removeAttribute("sizes");
        }
        // If site changed the src to something else, don't overwrite
        delete img.dataset.pgImage;
      }
      delete img.dataset.pgIgnore;
      delete img.dataset.pgBackground;
    }
    state.images.clear();
    for (const entry of state.overlays) {
      entry.overlay.remove();
      entry.observer.disconnect();
      window.removeEventListener("resize", entry.resize);
      // Restore the exact inline value, including an originally empty value
      // or an original inline "static".
      entry.parent.style.position = entry.parentPosition;
    }
    state.overlays = [];
    for (const span of state.injected) span.remove();
    state.injected.clear();
    document.querySelectorAll("[data-pg-translated]").forEach((element) => {
      delete element.dataset.pgTranslated;
    });
    state.active = false;
    if (state.lazyObserver) {
      state.lazyObserver.disconnect();
      state.lazyObserver = null;
    }
    if (state.observer) {
      state.observer.disconnect();
      state.observer = null;
    }
    send({ type: "PG_SET_BADGE", text: "" });
    toast("PageGlyph: original page restored.");
  }

  function startObserver() {
    if (state.observer) return;
    state.observer = new MutationObserver((mutations) => {
      if (!state.active || state.running) return;
      let relevant = false;
      for (const mutation of mutations) {
        if (mutation.target && mutation.target.closest && mutation.target.closest("[data-pg-ignore], .pg-bilingual, .pg-canvas-overlay")) {
          continue;
        }
        for (const node of mutation.addedNodes) {
          if (node.nodeType === Node.ELEMENT_NODE && node.closest && node.closest("[data-pg-ignore]")) continue;
          relevant = true;
        }
        for (const node of mutation.removedNodes) {
          if (state.overlays.some((entry) => entry.overlay === node)) relevant = false;
        }
      }
      if (!relevant) return;
      clearTimeout(state.scheduled);
      state.scheduled = setTimeout(async () => {
        if (!state.running) await translateNewContent();
      }, 900);
    });
    state.observer.observe(document.body, { childList: true, subtree: true, characterData: false });
  }

  async function translateNewContent() {
    state.running = true;
    try {
      if (state.settings.translateText) {
        const entries = priorityEntries(textEntries(document.body));
        const near = entries.filter((entry) => entry.band <= 1);
        const far = entries.filter((entry) => entry.band > 1);
        await translateTextEntries(near);
        if (far.length) {
          if (state.settings.lazyTranslate) observeLazyText(far);
          else await translateTextEntries(far);
        }
      }
      if (state.settings.translateImages) await translateImages(document.body);
      if (state.settings.translateSvg) await translateSvg(document.body);
    } catch (_) {
      /* transient nodes disappear while translating */
    } finally {
      state.running = false;
    }
  }

  function toast(message, isError) {
    let element = document.getElementById("pg-toast");
    if (!element) {
      element = document.createElement("div");
      element.id = "pg-toast";
      element.dataset.pgIgnore = "1";
      element.style.cssText = [
        "position:fixed",
        "left:16px",
        "bottom:16px",
        "z-index:2147483647",
        "max-width:380px",
        "padding:10px 14px",
        "border-radius:10px",
        "font:13px/1.45 ui-sans-serif,system-ui,sans-serif",
        "color:#fff",
        "background:#1f3d34",
        "box-shadow:0 6px 24px rgba(0,0,0,.28)",
      ].join(";");
      document.documentElement.appendChild(element);
    }
    element.textContent = message;
    element.style.background = isError ? "#7a2e2a" : "#1f3d34";
    clearTimeout(element._timer);
    element._timer = setTimeout(() => element.remove(), 5000);
  }

  async function translateImageUrl(url) {
    state.settings = await S.getSettings();
    try {
      let dataUrl = url;
      if (!url.startsWith("data:")) {
        const response = await send({ type: "PG_FETCH_IMAGE", url });
        if (!response.ok) throw new Error(response.error);
        dataUrl = response.dataUrl;
      }
      const response = await send({
        type: "PG_TRANSLATE_IMAGE",
        dataUrl,
        sourceLang: state.settings.sourceLang,
        targetLang: state.settings.targetLang,
      });
      if (!response.ok || !response.result.image) throw new Error(response.error || "translation failed");
      const target = Array.from(document.images).find((img) => img.currentSrc === url || img.src === url);
      if (target) {
        state.images.set(target, { src: target.getAttribute("src"), srcset: target.getAttribute("srcset"), sizes: target.getAttribute("sizes") });
        target.removeAttribute("srcset");
        target.src = `data:${response.result.mediaType || "image/jpeg"};base64,${response.result.image}`;
        target.dataset.pgImage = "1";
      } else {
        window.open(`data:${response.result.mediaType || "image/jpeg"};base64,${response.result.image}`, "_blank");
      }
    } catch (error) {
      toast(`PageGlyph: ${error.message || error}`, true);
    }
  }

  // Opt-in per-site auto translation.  The options page stores bare domains;
  // subdomains match as well.  Only the top frame starts automatic work.
  (async function autoTranslateIfEnabled() {
    try {
      if (window.top !== window || !location.hostname) return;
      const settings = await S.getSettings();
      const host = location.hostname.replace(/^www\./i, "").toLowerCase();
      const sites = (settings.autoTranslateSites || [])
        .map((site) => String(site).replace(/^https?:\/\//i, "").replace(/\/.*$/, "").replace(/^www\./i, "").toLowerCase())
        .filter(Boolean);
      const matches = sites.some((site) => host === site || host.endsWith("." + site));
      if (matches && (settings.translateText || settings.translateImages || settings.translateCanvas || settings.translateSvg)) {
        await translatePage();
      }
    } catch (error) {
      console.debug("PageGlyph auto-translate skipped", error);
    }
  })();

  // Listen for settings changes from popup/options pages.
  // chrome.storage.onChanged fires in all extension contexts including content scripts.
  try {
    chrome.storage.onChanged.addListener((changes, areaName) => {
      if (areaName !== 'sync') return;
      // Any identity-relevant setting changed → invalidate current generation
      const identityKeys = ['sourceLang', 'targetLang', 'displayMode', 'translateText', 'translateImages', 'translateCanvas', 'translateSvg'];
      const hasIdentityChange = identityKeys.some(k => k in changes);
      if (hasIdentityChange && state.ctx) {
        state.ctx.invalidate();
        state.ctx = null;
      }
    });
  } catch (_) {
    // storage API may not be available in some contexts
  }

  chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
    if (!message || !message.type) return false;
    if (message.type === "PG_TRANSLATE_PAGE") {
      translatePage().then(() => sendResponse({ ok: true })).catch((error) => sendResponse({ ok: false, error: String(error) }));
      return true;
    }
    if (message.type === "PG_REVERT_PAGE") {
      revertPage();
      sendResponse({ ok: true });
      return true;
    }
    if (message.type === "PG_SETTINGS_CHANGED") {
      // Settings changed externally (options page, popup) — invalidate
      // current generation so in-flight translations are discarded.
      if (state.ctx) {
        state.ctx.invalidate();
        state.ctx = null;
      }
      sendResponse({ ok: true });
      return true;
    }
    if (message.type === "PG_TRANSLATE_IMAGE_URL") {
      translateImageUrl(message.url).then(() => sendResponse({ ok: true }));
      return true;
    }
    if (message.type === "PG_PAGE_STATUS") {
      sendResponse({
        ok: true,
        active: state.active,
        texts: state.originals.size,
        images: state.images.size,
        overlays: state.overlays.length,
      });
      return true;
    }
    return false;
  });
})();
