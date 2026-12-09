/* PageGlyph Web shell: browser chrome + proxy iframe + translation routing. */
(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const frame = $("page");
  const STORAGE_KEY = "pageglyph.web.settings";

  const DEFAULTS = {
    sourceLang: "auto",
    targetLang: "en",
    displayMode: "replace",
    translateText: true,
    translateImages: true,
    translateCanvas: true,
    translateSvg: true,
    autoDynamic: true,
    autoTranslate: false,
    selectionTranslate: true,
    minImageSize: 100,
    backend: "server",
    webllmModel: "Qwen2.5-1.5B-Instruct-q4f16_1-MLC",
    browserConsent: false,
  };

  const state = {
    config: null,
    settings: loadSettings(),
    token: sessionStorage.getItem("pageglyph.web.token") || "",
    history: [],
    index: -1,
    loadId: 0,
    current: "",
    nonce: "",
    ready: false,
    cancelled: false,
    pending: 0,
    engine: null,
    engineLoading: null,
    toastTimer: null,
    busy: { timer: null, started: 0, done: 0, total: 0, label: "" },
    translated: false,
  };

  function loadSettings() {
    try {
      return { ...DEFAULTS, ...(JSON.parse(localStorage.getItem(STORAGE_KEY) || "{}")) };
    } catch (_) {
      return { ...DEFAULTS };
    }
  }

  function persistSettings() {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(state.settings));
    } catch (_) {
      /* private mode */
    }
  }

  async function ensureSession() {
    if (!state.token) return;
    try {
      await fetch("/web/session", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ token: state.token }),
      });
    } catch (_) {
      /* the proxy request will report an auth failure */
    }
  }

  function authHeaders(extra) {
    const headers = { ...(extra || {}) };
    if (state.token) headers.Authorization = `Bearer ${state.token}`;
    return headers;
  }

  function toast(message, isError) {
    const element = $("toast");
    element.textContent = message;
    element.style.background = isError ? "var(--danger)" : "";
    element.hidden = false;
    clearTimeout(state.toastTimer);
    state.toastTimer = setTimeout(() => (element.hidden = true), 5000);
  }

  function setStatus(text, kind, busy) {
    $("status").textContent = text;
    $("status").dataset.kind = kind || "";
    $("status").title = text;
    $("statusSpinner").hidden = !busy;
  }

  function startBusy(label) {
    if (state.busy.timer) clearInterval(state.busy.timer);
    state.busy.started = Date.now();
    state.busy.label = label;
    state.busy.done = 0;
    state.busy.total = 0;
    $("toolbarProgress").hidden = false;
    $("toolbarProgressBar").style.width = "4%";
    $("translate").disabled = true;
    $("cancel").hidden = false;
    setStatus(`${label}… 0s`, "", true);
    state.busy.timer = setInterval(() => {
      const elapsed = Math.round((Date.now() - state.busy.started) / 1000);
      const progress = state.busy.total ? ` (${state.busy.done}/${state.busy.total})` : "";
      setStatus(`${state.busy.label}… ${elapsed}s${progress}`, "", true);
    }, 1000);
  }

  function updateBusy(done, total, label) {
    if (label) state.busy.label = label;
    state.busy.done = done || 0;
    state.busy.total = total || 0;
    $("toolbarProgressBar").style.width = state.busy.total
      ? `${Math.max(4, Math.min(100, Math.round((state.busy.done / state.busy.total) * 100)))}%`
      : "35%";
    const elapsed = Math.round((Date.now() - state.busy.started) / 1000);
    const progress = state.busy.total ? ` (${state.busy.done}/${state.busy.total})` : "";
    setStatus(`${state.busy.label}… ${elapsed}s${progress}`, "", true);
  }

  function stopBusy(text, kind) {
    if (state.busy.timer) {
      clearInterval(state.busy.timer);
      state.busy.timer = null;
    }
    $("toolbarProgress").hidden = true;
    $("toolbarProgressBar").style.width = "0%";
    $("translate").disabled = false;
    $("cancel").hidden = true;
    setStatus(text || "Ready", kind || "", false);
  }

  function normalizeUrl(value) {
    let text = String(value || "").trim();
    if (!text) throw new Error("Enter a URL");
    if (!/^[a-z][a-z0-9+.-]*:/i.test(text)) text = `https://${text}`;
    const url = new URL(text);
    if (url.protocol !== "http:" && url.protocol !== "https:") {
      throw new Error("Only http and https URLs are supported");
    }
    return url.href;
  }

  function updateNav() {
    $("back").disabled = state.index <= 0;
    $("forward").disabled = state.index < 0 || state.index >= state.history.length - 1;
  }

  function load(url, options) {
    const opts = options || {};
    const raw = String(url || "").trim();
    let normalized;
    try {
      normalized = normalizeUrl(raw);
    } catch (error) {
      toast(String(error.message || error), true);
      return;
    }
    if (opts.push !== false) {
      state.history = state.history.slice(0, state.index + 1);
      state.history.push(normalized);
      state.index = state.history.length - 1;
    }
    state.current = normalized;
    state.nonce = "";
    state.ready = false;
    state.cancelled = false;
    $("url").value = normalized;
    $("cancel").hidden = true;
    frame.hidden = false;
    stopBusy("Loading…");
    const loadId = ++state.loadId;
    ensureSession().finally(() => {
      if (state.loadId === loadId) {
        frame.src = `/web/proxy?url=${encodeURIComponent(normalized)}`;
      }
    });
    updateNav();
  }

  function send(type, payload) {
    if (!state.nonce || !frame.contentWindow) return;
    frame.contentWindow.postMessage({ type, nonce: state.nonce, ...(payload || {}) }, "*");
  }

  function bridgeSettings() {
    return {
      translateText: state.settings.translateText,
      translateImages: state.settings.translateImages,
      translateCanvas: state.settings.translateCanvas,
      translateSvg: state.settings.translateSvg,
      displayMode: state.settings.displayMode,
      sourceLang: state.settings.sourceLang,
      targetLang: state.settings.targetLang,
      minImageSize: state.settings.minImageSize,
      autoDynamic: state.settings.autoDynamic,
      selectionTranslate: state.settings.selectionTranslate,
    };
  }

  function translate() {
    if (state.busy.timer) return;
    if (!state.ready) {
      toast("The page is still loading.", true);
      return;
    }
    state.cancelled = false;
    state.translated = false;
    send("pg-translate");
    startBusy("Translating");
  }

  function revert() {
    state.translated = false;
    send("pg-revert");
    stopBusy("Original");
  }

  function cancel() {
    state.cancelled = true;
    state.translated = false;
    send("pg-cancel");
    stopBusy("Cancelled");
  }

  // ---- translation backends ---------------------------------------
  async function translateServer(texts, sourceLang, targetLang) {
    const response = await fetch("/api/v1/translate/text", {
      method: "POST",
      headers: authHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({ texts, sourceLang, targetLang }),
    });
    if (!response.ok) {
      let message = `HTTP ${response.status}`;
      try {
        const body = await response.json();
        message = (body.error && body.error.message) || body.detail || message;
      } catch (_) {
        /* not JSON */
      }
      throw new Error(message);
    }
    const body = await response.json();
    return body.translations || [];
  }

  async function fetchImage(url) {
    const response = await fetch("/api/v1/fetch-image", {
      method: "POST",
      headers: authHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({ url }),
    });
    if (!response.ok) throw new Error(`image fetch HTTP ${response.status}`);
    const body = await response.json();
    return body.dataUrl || "";
  }

  async function translateImage(data) {
    let dataUrl = data.dataUrl || "";
    if (!dataUrl && data.url) dataUrl = await fetchImage(data.url);
    if (!dataUrl) return null;
    const response = await fetch("/api/v1/translate/image", {
      method: "POST",
      headers: authHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({
        image: dataUrl,
        sourceLang: data.sourceLang || state.settings.sourceLang,
        targetLang: data.targetLang || state.settings.targetLang,
      }),
    });
    if (!response.ok) throw new Error(`image translation HTTP ${response.status}`);
    const body = await response.json();
    if (!body.image) return null;
    return { image: body.image, mediaType: body.mediaType || "image/jpeg" };
  }

  // ---- optional WebLLM --------------------------------------------
  function loadScript(src) {
    return new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = src;
      script.onload = () => resolve();
      script.onerror = () => reject(new Error(`could not load ${src}`));
      document.head.appendChild(script);
    });
  }

  function parseTranslations(content, expected) {
    let text = String(content || "").trim();
    text = text.replace(/^```(?:json)?\s*/i, "").replace(/\s*```$/, "").trim();
    const start = text.indexOf("[");
    const end = text.lastIndexOf("]");
    if (start >= 0 && end > start) {
      const raw = text.slice(start, end + 1);
      for (const candidate of [raw, raw.replace(/"\s+"/g, '","')]) {
        try {
          const parsed = JSON.parse(candidate);
          if (Array.isArray(parsed)) {
            if (parsed.length === expected) return parsed.map(String);
            if (expected === 1 && parsed.length > 1) return [String(parsed[0])];
          }
        } catch (_) {
          /* lines next */
        }
      }
    }
    const lines = text
      .split(/\r?\n/)
      .map((line) => line.replace(/^\s*(?:\d+[.)]|[-*])\s*/, "").trim())
      .filter(Boolean);
    if (lines.length === expected) return lines;
    if (expected === 1 && text) return [text];
    throw new Error("the browser model returned the wrong number of segments");
  }

  async function ensureWebLLM() {
    if (state.engine) return state.engine;
    if (state.engineLoading) {
      await state.engineLoading;
      return state.engine;
    }
    state.engineLoading = (async () => {
      if (!globalThis.PageGlyphWebLLM) await loadScript("/web/vendor/webllm.js");
      if (!globalThis.PageGlyphWebLLM) throw new Error("WebLLM is not installed");
      if (!navigator.gpu) throw new Error("WebGPU is not available in this browser");
      setStatus("Loading browser model…");
      state.engine = await globalThis.PageGlyphWebLLM.CreateMLCEngine(
        state.settings.webllmModel,
        {
          initProgressCallback: (progress) => {
            setStatus(String((progress && progress.text) || "Loading browser model…"));
          },
        }
      );
      setStatus("Browser model ready");
      return state.engine;
    })().finally(() => {
      state.engineLoading = null;
    });
    await state.engineLoading;
    return state.engine;
  }

  async function translateWebLLM(texts, sourceLang, targetLang) {
    const engine = await ensureWebLLM();
    const batches = [];
    let current = [];
    let used = 0;
    for (const text of texts) {
      if (current.length && (current.length >= 6 || used + text.length > 2000)) {
        batches.push(current);
        current = [];
        used = 0;
      }
      current.push(text);
      used += text.length;
    }
    if (current.length) batches.push(current);
    const out = [];
    for (const batch of batches) {
      const messages = [
        {
          role: "system",
          content:
            `You are a professional translation engine. Translate every item from ` +
            `${sourceLang} to ${targetLang}. Return ONLY a JSON array of ${batch.length} ` +
            "strings in the same order. No explanations.",
        },
        { role: "user", content: JSON.stringify({ texts: batch }) },
      ];
      const response = await engine.chat.completions.create({
        messages,
        temperature: 0.1,
        max_tokens: 1024,
        stream: false,
      });
      const content = response && response.choices && response.choices[0];
      out.push(
        ...parseTranslations(content && content.message ? content.message.content : "", batch.length)
      );
    }
    return out;
  }

  async function handleTextRequest(data) {
    const texts = data.texts || [];
    try {
      let translations = null;
      if (
        state.settings.backend === "webllm" &&
        state.settings.browserConsent &&
        state.config &&
        state.config.browserAI
      ) {
        try {
          translations = await translateWebLLM(
            texts,
            data.sourceLang || state.settings.sourceLang,
            data.targetLang || state.settings.targetLang
          );
        } catch (error) {
          toast(`Browser model failed: ${error.message}. Using the server.`, true);
        }
      }
      if (!translations) {
        translations = await translateServer(
          texts,
          data.sourceLang || state.settings.sourceLang,
          data.targetLang || state.settings.targetLang
        );
      }
      send("pg-text-result", {
        requestId: data.requestId,
        translations: state.cancelled ? null : translations,
      });
    } catch (error) {
      send("pg-request-error", { requestId: data.requestId, error: String(error.message || error) });
    }
  }

  async function handleImageRequest(data) {
    try {
      const result = state.cancelled ? null : await translateImage(data);
      send("pg-image-result", { requestId: data.requestId, result });
    } catch (error) {
      send("pg-request-error", { requestId: data.requestId, error: String(error.message || error) });
    }
  }

  // ---- iframe messages --------------------------------------------
  window.addEventListener("message", (event) => {
    if (event.source !== frame.contentWindow) return;
    const data = event.data;
    if (!data || typeof data.type !== "string") return;
    switch (data.type) {
      case "pg-ready":
        state.nonce = String(data.nonce || "");
        state.ready = true;
        if (data.url) {
          state.current = data.url;
          $("url").value = data.url;
          if (state.index >= 0 && state.history[state.index] !== data.url) {
            state.history[state.index] = data.url;
          }
        }
        if (data.lang) {
          const language = String(data.lang).toLowerCase().split("-")[0];
          const sourceOptions = Array.from($("sourceLang").options);
          if (
            state.settings.sourceLang === "auto" &&
            sourceOptions.some((option) => option.value === language)
          ) {
            state.settings.sourceLang = language;
            $("sourceLang").value = language;
          }
          const targetOptions = Array.from($("targetLang").options);
          const browserLanguage = (navigator.language || "").split("-")[0].toLowerCase();
          if (
            language === state.settings.targetLang &&
            browserLanguage &&
            browserLanguage !== language &&
            targetOptions.some((option) => option.value === browserLanguage)
          ) {
            state.settings.targetLang = browserLanguage;
            $("targetLang").value = browserLanguage;
            if ($("quickTarget").querySelector(`option[value="${browserLanguage}"]`)) {
              $("quickTarget").value = browserLanguage;
            }
          }
          persistSettings();
        }
        $("frameLoading").hidden = true;
        send("pg-configure", { settings: bridgeSettings() });
        stopBusy("Ready");
        if (state.settings.autoTranslate) translate();
        break;
      case "pg-status": {
        const labels = {
          translate: "Translating text",
          images: "Translating images",
          backgrounds: "Translating backgrounds",
          canvas: "Translating canvas",
          svg: "Translating SVG",
        };
        if (data.stage === "starting") {
          if (!state.busy.timer) startBusy("Translating");
          else updateBusy(0, 0, "Translating");
        } else if (labels[data.stage]) {
          if (!state.busy.timer) startBusy(labels[data.stage]);
          else updateBusy(data.done, data.total, labels[data.stage]);
        } else if (data.stage === "done") {
          state.translated = true;
          stopBusy("Translated");
        } else if (data.stage === "cancelled") {
          state.translated = false;
          stopBusy("Cancelled");
        } else if (data.stage === "error") {
          state.translated = false;
          stopBusy(data.text || "Translation failed", "error");
        } else if (data.stage === "original") {
          state.translated = false;
          stopBusy("Original");
        }
        break;
      }
      case "pg-request-text":
        handleTextRequest(data);
        break;
      case "pg-request-image":
        handleImageRequest(data);
        break;
      case "pg-navigate":
        load(data.url);
        break;
      case "pg-location":
        $("url").value = data.url;
        break;
      case "pg-finished":
        state.translated = true;
        stopBusy(`Translated ${data.texts || 0} text, ${data.images || 0} images`);
        break;
      case "pg-reverted":
        state.translated = false;
        stopBusy("Original");
        break;
      default:
        break;
    }
  });

  // ---- UI wiring ---------------------------------------------------
  $("urlForm").addEventListener("submit", (event) => {
    event.preventDefault();
    load($("url").value);
  });
  $("back").addEventListener("click", () => {
    if (state.index > 0) {
      state.index -= 1;
      load(state.history[state.index], { push: false });
    }
  });
  $("forward").addEventListener("click", () => {
    if (state.index < state.history.length - 1) {
      state.index += 1;
      load(state.history[state.index], { push: false });
    }
  });
  $("reload").addEventListener("click", () => {
    if (state.current) load(state.current, { push: false });
  });
  $("translate").addEventListener("click", translate);
  $("original").addEventListener("click", revert);
  $("cancel").addEventListener("click", cancel);
  $("panelToggle").addEventListener("click", () => {
    const panel = $("panel");
    panel.hidden = !panel.hidden;
  });
  $("panelClose").addEventListener("click", () => ($("panel").hidden = true));
  $("save").addEventListener("click", saveSettings);
  $("retranslate").addEventListener("click", () => {
    revert();
    setTimeout(translate, 150);
  });
  $("backend").addEventListener("change", syncBackendRows);
  $("quickTarget").addEventListener("change", () => {
    state.settings.targetLang = $("quickTarget").value;
    $("targetLang").value = state.settings.targetLang;
    persistSettings();
    if (state.translated && state.ready && !state.busy.timer) {
      revert();
      setTimeout(translate, 150);
    } else {
      toast("Target language updated. Press Translate to apply.");
    }
  });
  frame.addEventListener("load", () => {
    $("frameLoading").hidden = true;
  });
  document.addEventListener("keydown", (event) => {
    const tag = (event.target && event.target.tagName || "").toLowerCase();
    if (["input", "select", "textarea"].includes(tag)) return;
    if ((event.metaKey || event.ctrlKey) && event.key === "Enter") {
      event.preventDefault();
      translate();
    } else if (event.key === "Escape" && state.busy.timer) {
      event.preventDefault();
      cancel();
    }
  });
  function syncBackendRows() {
    const browserMode = $("backend").value === "webllm";
    $("webllmRow").hidden = !browserMode;
    $("consentRow").hidden = !browserMode;
    $("webllmHint").hidden = !browserMode;
  }

  function fillSelect(select, items, includeAuto) {
    select.innerHTML = "";
    if (includeAuto) {
      const option = document.createElement("option");
      option.value = "auto";
      option.textContent = "Detect language";
      select.appendChild(option);
    }
    for (const item of items) {
      if (item.code === "auto") continue;
      const option = document.createElement("option");
      option.value = item.code;
      option.textContent = item.name;
      select.appendChild(option);
    }
  }

  function applySettingsToUi() {
    const settings = state.settings;
    $("sourceLang").value = settings.sourceLang;
    $("targetLang").value = settings.targetLang;
    if ($("quickTarget").options.length) $("quickTarget").value = settings.targetLang;
    $("displayMode").value = settings.displayMode;
    $("translateText").checked = settings.translateText;
    $("translateImages").checked = settings.translateImages;
    $("translateCanvas").checked = settings.translateCanvas;
    $("translateSvg").checked = settings.translateSvg;
    $("autoDynamic").checked = settings.autoDynamic;
    $("autoTranslate").checked = settings.autoTranslate;
    $("selectionTranslate").checked = settings.selectionTranslate;
    $("minImageSize").value = settings.minImageSize;
    $("backend").value = settings.backend;
    $("webllmModel").value = settings.webllmModel;
    $("browserConsent").checked = settings.browserConsent;
    $("token").value = state.token;
    syncBackendRows();
  }

  function readSettingsFromUi() {
    const settings = {
      sourceLang: $("sourceLang").value,
      targetLang: $("targetLang").value,
      displayMode: $("displayMode").value,
      translateText: $("translateText").checked,
      translateImages: $("translateImages").checked,
      translateCanvas: $("translateCanvas").checked,
      translateSvg: $("translateSvg").checked,
      autoDynamic: $("autoDynamic").checked,
      autoTranslate: $("autoTranslate").checked,
      selectionTranslate: $("selectionTranslate").checked,
      minImageSize: Math.max(16, Number($("minImageSize").value) || 100),
      backend: $("backend").value,
      webllmModel: $("webllmModel").value.trim() || DEFAULTS.webllmModel,
      browserConsent: $("browserConsent").checked,
    };
    return settings;
  }

  async function saveSettings() {
    state.settings = readSettingsFromUi();
    persistSettings();
    $("quickTarget").value = state.settings.targetLang;
    const token = $("token").value.trim();
    state.token = token;
    if (token) sessionStorage.setItem("pageglyph.web.token", token);
    else sessionStorage.removeItem("pageglyph.web.token");
    try {
      const response = await fetch("/web/session", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ token }),
      });
      if (!response.ok) toast("The API token was rejected.", true);
    } catch (_) {
      /* local servers may not need a session */
    }
    send("pg-configure", { settings: bridgeSettings() });
    setStatus("Settings applied");
    toast("Settings applied. Re-translate to update the page.");
  }

  async function boot() {
    try {
      const response = await fetch("/web/config");
      state.config = await response.json();
    } catch (_) {
      state.config = { browserAI: false, sourceLangs: [], targetLangs: [], tokenRequired: false };
    }
    fillSelect($("sourceLang"), state.config.sourceLangs || [], true);
    fillSelect($("targetLang"), state.config.targetLangs || [], false);
    fillSelect($("quickTarget"), state.config.targetLangs || [], false);
    if (!state.config.browserAI) {
      const option = $("backend").querySelector('option[value="webllm"]');
      if (option) {
        option.disabled = true;
        option.textContent = "Browser WebLLM (not installed)";
      }
    }
    $("tokenRow").hidden = !state.config.tokenRequired;
    applySettingsToUi();
    if (state.token) {
      fetch("/web/session", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ token: state.token }),
      }).catch(() => {});
    }
    const initial = new URLSearchParams(location.search).get("url");
    if (initial) load(initial);
    updateNav();
  }

  boot();
})();
