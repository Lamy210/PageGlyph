/* Shared, engine-independent logic for optional in-browser translation.
 *
 * Loaded as a classic script in the offscreen document and imported directly
 * by the Node tests.  It contains no network or DOM access of its own; the
 * engine adapters receive the WebLLM / Transformers.js globals from the
 * bundle loaded by the offscreen page.
 */
(function (global) {
  "use strict";

  const LANGUAGE_NAMES = {
    ja: "Japanese",
    en: "English",
    zh: "Simplified Chinese",
    "zh-hant": "Traditional Chinese",
    ko: "Korean",
    fr: "French",
    de: "German",
    es: "Spanish",
    pt: "Portuguese",
    it: "Italian",
    ru: "Russian",
    uk: "Ukrainian",
    ar: "Arabic",
    hi: "Hindi",
    th: "Thai",
    vi: "Vietnamese",
    id: "Indonesian",
    nl: "Dutch",
    pl: "Polish",
    tr: "Turkish",
    auto: "the source language",
  };

  function languageName(code) {
    const key = String(code || "").toLowerCase();
    return LANGUAGE_NAMES[key] || String(code || "");
  }

  function chunkTexts(texts, maxItems, maxChars) {
    const items = Math.max(1, Number(maxItems) || 6);
    const chars = Math.max(1, Number(maxChars) || 2000);
    const batches = [];
    let current = [];
    let used = 0;
    for (const text of texts) {
      const length = String(text || "").length;
      if (current.length && (current.length >= items || used + length > chars)) {
        batches.push(current);
        current = [];
        used = 0;
      }
      current.push(text);
      used += length;
    }
    if (current.length) batches.push(current);
    return batches;
  }

  function buildMessages(texts, sourceLang, targetLang) {
    const source = languageName(sourceLang);
    const target = languageName(targetLang);
    const system =
      `You are a professional translation engine. Translate every item from ${source} ` +
      `to ${target}. Return ONLY a JSON array of ${texts.length} strings, in the same ` +
      "order. No explanations and no markdown. Preserve names, numbers and punctuation.";
    return [
      { role: "system", content: system },
      { role: "user", content: JSON.stringify({ texts }) },
    ];
  }

  function parseArray(text, expected) {
    const start = text.indexOf("[");
    const end = text.lastIndexOf("]");
    if (start < 0 || end <= start) return null;
    const raw = text.slice(start, end + 1);
    for (const candidate of [raw, raw.replace(/"\s+"/g, '","')]) {
      try {
        const parsed = JSON.parse(candidate);
        if (!Array.isArray(parsed)) continue;
        if (parsed.length === expected) return parsed.map((item) => String(item));
        // Small models sometimes append an extra sentence.  For a single input
        // the first item is still the translation; never reorder multi-item
        // batches.
        if (expected === 1 && parsed.length > 1) return [String(parsed[0])];
      } catch (_) {
        /* try the repaired form, then lines */
      }
    }
    return null;
  }

  function parseTranslations(content, expected) {
    let text = String(content || "").trim();
    text = text.replace(/^```(?:json)?\s*/i, "").replace(/\s*```$/, "").trim();
    const parsed = parseArray(text, expected);
    if (parsed) return parsed;
    const lines = text
      .split(/\r?\n/)
      .map((line) => line.replace(/^\s*(?:\d+[.)]|[-*])\s*/, "").trim())
      .filter(Boolean);
    if (lines.length === expected) return lines;
    if (expected === 1 && text) return [text];
    throw new Error(`model returned ${lines.length} segments, expected ${expected}`);
  }

  async function translateWithWebLLM(engine, texts, sourceLang, targetLang, options) {
    const opts = options || {};
    const batches = chunkTexts(texts, opts.maxItems || 6, opts.maxChars || 2000);
    const translated = [];
    for (const batch of batches) {
      const response = await engine.chat.completions.create({
        messages: buildMessages(batch, sourceLang, targetLang),
        temperature: 0.1,
        max_tokens: opts.maxTokens || 1024,
        stream: false,
      });
      const content = response && response.choices && response.choices[0];
      translated.push(
        ...parseTranslations(content && content.message ? content.message.content : "", batch.length)
      );
    }
    return translated;
  }

  async function loadWebLLM(model, onProgress) {
    const lib = global.PageGlyphWebLLM;
    if (!lib || typeof lib.CreateMLCEngine !== "function") {
      throw new Error("WebLLM is not bundled; rebuild the extension");
    }
    if (!global.navigator || !global.navigator.gpu) {
      throw new Error("WebGPU is not available in this browser");
    }
    return await lib.CreateMLCEngine(model, {
      initProgressCallback: (progress) => {
        if (onProgress) onProgress(progress || {});
      },
    });
  }

  async function loadWasm(model, onProgress) {
    const lib = global.PageGlyphTransformers;
    if (!lib || typeof lib.pipeline !== "function") {
      throw new Error("WASM engine is not installed (see docs/browser-ai.md)");
    }
    if (lib.env && lib.env.backends && lib.env.backends.onnx && lib.env.backends.onnx.wasm) {
      if (global.chrome && global.chrome.runtime && global.chrome.runtime.getURL) {
        lib.env.backends.onnx.wasm.wasmPaths = global.chrome.runtime.getURL("vendor/wasm/");
      }
    }
    return await lib.pipeline("translation", model, {
      dtype: "q8",
      progress_callback: (progress) => {
        if (onProgress) onProgress(progress || {});
      },
    });
  }

  async function translateWithWasm(pipe, texts) {
    const translated = [];
    for (const text of texts) {
      const result = await pipe(String(text), { max_length: 512 });
      const item = Array.isArray(result) ? result[0] : result;
      translated.push(String((item && (item.translation_text || item.generated_text)) || "").trim());
    }
    return translated;
  }

  const API = {
    LANGUAGE_NAMES,
    languageName,
    chunkTexts,
    buildMessages,
    parseTranslations,
    translateWithWebLLM,
    translateWithWasm,
    loadWebLLM,
    loadWasm,
  };

  global.PageGlyphBrowserAI = API;
  if (typeof module !== "undefined" && module.exports) module.exports = API;
})(typeof globalThis !== "undefined" ? globalThis : this);
