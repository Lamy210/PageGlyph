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
    reader: {
      active: false,
      chapterId: "",
      data: null,
      pages: [],
      observer: null,
      queue: [],
      running: 0,
      auto: false,
      controller: null,
      translated: 0,
      neighbors: { previous: null, next: null },
      order: [],
      currentIndex: 0,
      scrollBound: false,
      progress: { timer: null, started: 0, activeIndex: -1 },
      log: [],
      mode: "chapter",
      mangaId: "",
      list: null,
      listLang: "en",
    },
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

  function parseMangaDexManga(value) {
    try {
      const url = new URL(String(value || ""));
      if (!/(^|\.)mangadex\.org$/i.test(url.hostname)) return "";
      const match = url.pathname.match(/\/title\/([0-9a-f-]{36})/i);
      return match ? match[1].toLowerCase() : "";
    } catch (_) {
      return "";
    }
  }

  function parseMangaDexChapter(value) {
    const text = String(value || "").trim();
    if (/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(text)) {
      return text.toLowerCase();
    }
    try {
      const url = new URL(text);
      if (!/(^|\.)mangadex\.org$/i.test(url.hostname)) return "";
      const match = url.pathname.match(/\/chapter\/([0-9a-f-]{36})/i);
      return match ? match[1].toLowerCase() : "";
    } catch (_) {
      return "";
    }
  }

  function formatMs(value) {
    return value == null ? "—" : `${Math.round(Number(value))} ms`;
  }

  function escapeHtml(value) {
    return String(value).replace(/[&<>"']/g, (character) => ({
      "&": "&amp;",
      "<": "&lt;",
      ">": "&gt;",
      '"': "&quot;",
      "'": "&#39;",
    }[character]));
  }

  function load(url, options) {
    const opts = options || {};
    const raw = String(url || "").trim();
    let normalized;
    try {
      normalized = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(raw)
        ? `https://mangadex.org/chapter/${raw.toLowerCase()}`
        : normalizeUrl(raw);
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
    const chapterId = parseMangaDexChapter(normalized);
    if (chapterId) {
      stopBusy("Loading…");
      frame.removeAttribute("src");
      frame.hidden = true;
      openReader(chapterId);
      updateNav();
      return;
    }
    const mangaId = parseMangaDexManga(normalized);
    if (mangaId) {
      stopBusy("Loading…");
      frame.removeAttribute("src");
      frame.hidden = true;
      openManga(mangaId);
      updateNav();
      return;
    }
    closeReader();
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
    };
  }

  function translate() {
    if (state.reader.active && state.reader.mode === "list") {
      toast("Choose a chapter first.", true);
      return;
    }
    if (state.reader.active) {
      state.reader.auto = true;
      if (!state.reader.controller) state.reader.controller = new AbortController();
      queueVisiblePages();
      readerLog("Translate visible requested");
      setReaderActivity("Queued…", true);
      $("cancel").hidden = false;
      return;
    }
    if (!state.ready) {
      toast("The page is still loading.", true);
      return;
    }
    state.cancelled = false;
    send("pg-translate");
    startBusy("Translating");
    $("cancel").hidden = false;
  }

  function revert() {
    if (state.reader.active && state.reader.mode === "list") {
      toast("Choose a chapter first.", true);
      return;
    }
    if (state.reader.active) {
      showAllOriginal();
      return;
    }
    send("pg-revert");
    stopBusy("Original");
    $("cancel").hidden = true;
  }

  function cancel() {
    if (state.reader.active && state.reader.mode === "list") {
      return;
    }
    if (state.reader.active) {
      cancelReader();
      $("cancel").hidden = true;
      return;
    }
    state.cancelled = true;
    send("pg-cancel");
    stopBusy("Cancelled");
    $("cancel").hidden = true;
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

  // ---- MangaDex chapter reader ------------------------------------
  function readerPageUrl(kind, index) {
    return `/web/manga/mangadex/${kind}/${state.reader.chapterId}/${index}`;
  }

  function readerLog(message) {
    const line = `[${new Date().toLocaleTimeString()}] ${message}`;
    state.reader.log.push(line);
    if (state.reader.log.length > 80) state.reader.log.shift();
    $("readerLogLines").textContent = state.reader.log.join("\n");
    $("readerLog").scrollTop = $("readerLog").scrollHeight;
  }

  function setReaderActivity(text, busy) {
    $("readerActivityText").textContent = text;
    $("readerSpinner").hidden = !busy;
    setStatus(text, "", busy);
  }

  function setReaderProgress(done, total, busy) {
    const bar = $("readerProgressBar");
    if (total > 0) {
      bar.classList.remove("indeterminate");
      const percent = Math.round((done / total) * 100);
      bar.style.width = `${Math.max(busy ? 4 : 0, Math.min(100, percent))}%`;
      bar.classList.toggle("working", Boolean(busy));
    } else if (busy) {
      bar.classList.add("indeterminate");
    } else {
      bar.classList.remove("indeterminate");
      bar.classList.remove("working");
      bar.style.width = "0";
    }
  }

  function startReaderTimer() {
    stopReaderTimer();
    state.reader.progress.started = Date.now();
    state.reader.progress.timer = setInterval(() => {
      if (!state.reader.active) return;
      const elapsed = Math.round((Date.now() - state.reader.progress.started) / 1000);
      const index = state.reader.progress.activeIndex;
      const page = state.reader.pages[index];
      const queued = state.reader.queue.length;
      const label = page
        ? `Page ${index + 1} · OCR + translation · ${elapsed}s${queued ? ` · ${queued} queued` : ""}`
        : `Working · ${elapsed}s`;
      setReaderActivity(label, true);
      const elapsedEl = page && page.figure.querySelector(".pageLoading .elapsed");
      if (elapsedEl) elapsedEl.textContent = `${elapsed}s`;
    }, 1000);
  }

  function stopReaderTimer() {
    if (state.reader.progress.timer) {
      clearInterval(state.reader.progress.timer);
      state.reader.progress.timer = null;
    }
  }

  async function openReader(chapterId) {
    closeReader();
    state.reader.active = true;
    state.reader.mode = "chapter";
    state.reader.chapterId = chapterId;
    state.reader.list = null;
    await ensureSession();
    frame.hidden = true;
    $("reader").dataset.mode = "chapter";
    $("readerPages").hidden = false;
    $("readerList").hidden = true;
    $("reader").hidden = false;
    $("readerPages").innerHTML = "";
    $("readerTitle").textContent = "Loading chapter…";
    $("readerSub").textContent = "";
    $("readerStatus").textContent = "";
    $("readerPageCount").textContent = "";
    $("readerPage").value = "1";
    state.reader.log = [];
    $("readerLogLines").textContent = "";
    $("readerLog").hidden = true;
    setReaderProgress(0, 0, true);
    setReaderActivity("Loading chapter…", true);
    readerLog("Loading chapter…");
    state.reader.neighbors = { previous: null, next: null };
    $("readerPrev").disabled = true;
    $("readerNext").disabled = true;
    setStatus("Loading chapter…");
    try {
      const response = await fetch(`/web/manga/mangadex/chapter/${chapterId}`, {
        headers: authHeaders(),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
      if (!state.reader.active || state.reader.chapterId !== chapterId) return;
      state.reader.data = data;
      state.reader.mangaId = data.mangaId || "";
      $("readerChaptersButton").hidden = !data.mangaId;
      renderReader(data);
      if (data.originalLanguage) {
        state.settings.sourceLang = data.originalLanguage;
        $("sourceLang").value = data.originalLanguage;
        if ($("readerSource").querySelector(`option[value="${data.originalLanguage}"]`)) {
          $("readerSource").value = data.originalLanguage;
        }
        persistSettings();
      }
      setStatus(`${data.pageCount} pages`);
      updateReaderProgress();
      setReaderProgress(0, data.pageCount, false);
      setReaderActivity(
        `${data.pageCount} pages · ${data.originalLanguage || "auto"}`,
        false
      );
      readerLog(`Loaded "${data.title || "chapter"}" (${data.pageCount} pages)`);
      loadNeighbors(chapterId).catch(() => {});
      if (state.settings.autoTranslate) {
        state.reader.auto = true;
        setTimeout(queueVisiblePages, 150);
      }
    } catch (error) {
      setReaderActivity("Chapter failed", false);
      setReaderProgress(0, 0, false);
      readerLog(`Chapter failed: ${error.message || error}`);
      $("readerPages").innerHTML = `<p class="readerError">${escapeHtml(
        String(error.message || error)
      )}</p>`;
    }
  }

  async function openManga(mangaId, lang) {
    closeReader();
    state.reader.active = true;
    state.reader.mode = "list";
    state.reader.mangaId = mangaId;
    state.reader.listLang = String(lang || "en").toLowerCase();
    await ensureSession();
    frame.hidden = true;
    $("reader").hidden = false;
    $("reader").dataset.mode = "list";
    $("readerPages").hidden = true;
    $("readerList").hidden = false;
    $("readerTitle").textContent = "Loading chapters…";
    $("readerSub").textContent = "";
    $("readerListStatus").textContent = "";
    $("readerChapters").innerHTML = "";
    state.reader.log = [];
    $("readerLogLines").textContent = "";
    $("readerLog").hidden = true;
    setReaderProgress(0, 0, true);
    setReaderActivity("Loading chapters…", true);
    readerLog("Loading chapter list…");
    try {
      const response = await fetch(
        `/web/manga/mangadex/manga/${mangaId}?lang=${encodeURIComponent(state.reader.listLang)}`,
        { headers: authHeaders() }
      );
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
      if (!state.reader.active || state.reader.mode !== "list" || state.reader.mangaId !== mangaId) {
        return;
      }
      state.reader.list = data;
      renderChapterList(data);
    } catch (error) {
      setReaderActivity("Chapter list failed", false);
      setReaderProgress(0, 0, false);
      readerLog(`Chapter list failed: ${error.message || error}`);
      $("readerChapters").innerHTML = `<p class="readerError">${escapeHtml(
        String(error.message || error)
      )}</p>`;
    }
  }

  function renderChapterList(data) {
    const language = data.language || state.reader.listLang || "en";
    state.reader.listLang = language;
    $("readerTitle").textContent = data.title || "MangaDex";
    $("readerSub").textContent = `${data.chapterCount} chapters · ${language}`;
    $("readerListTitle").textContent = "Chapters";
    const select = $("readerListLang");
    select.innerHTML = "";
    const languages = data.languages && data.languages.length ? data.languages : [language];
    for (const code of languages) {
      const option = document.createElement("option");
      option.value = code;
      option.textContent = code;
      select.appendChild(option);
    }
    select.value = language;
    $("readerListStatus").textContent = `${data.chapterCount} chapters`;
    const container = $("readerChapters");
    container.innerHTML = "";
    for (const chapter of data.chapters || []) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "chapterRow";
      const name = document.createElement("span");
      name.className = "chapterName";
      const number = chapter.chapter ? `Ch. ${chapter.chapter}` : "Chapter";
      name.textContent = chapter.title ? `${number} — ${chapter.title}` : number;
      const pages = document.createElement("span");
      pages.textContent = `${chapter.pages}p${chapter.group ? ` · ${chapter.group}` : ""}`;
      button.append(name, pages);
      button.addEventListener("click", () =>
        load(`https://mangadex.org/chapter/${chapter.id}`)
      );
      container.appendChild(button);
    }
    setReaderProgress(0, data.chapterCount, false);
    setReaderActivity(`${data.chapterCount} chapters · ${language}`, false);
    readerLog(`Loaded "${data.title || "MangaDex"}" (${data.chapterCount} chapters, ${language})`);
  }

  function renderReader(data) {
    const title = data.title || "MangaDex";
    const chapter = data.chapter ? `Ch. ${data.chapter}` : "";
    $("readerTitle").textContent = chapter ? `${title} — ${chapter}` : title;
    $("readerSub").textContent = [
      `${data.pageCount} pages`,
      data.translatedLanguage || "",
      data.originalLanguage ? `source ${data.originalLanguage}` : "",
    ]
      .filter(Boolean)
      .join(" · ");
    const container = $("readerPages");
    container.innerHTML = "";
    state.reader.pages = [];
    state.reader.translated = 0;
    state.reader.order = [];
    state.reader.currentIndex = 0;
    state.reader.progress.activeIndex = -1;
    $("readerPageCount").textContent = `/ ${data.pageCount}`;
    $("readerPage").max = String(data.pageCount);
    $("readerPage").value = "1";
    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          const index = Number(entry.target.dataset.index);
          if (entry.isIntersecting && entry.boundingClientRect.height > 20) {
            entry.target.dataset.visible = "1";
            if (state.reader.auto) {
              enqueuePage(index);
              enqueuePage(index + 1);
              enqueuePage(index + 2);
            }
          } else {
            delete entry.target.dataset.visible;
          }
        }
      },
      { root: container, rootMargin: "1200px 0px", threshold: 0.01 }
    );
    state.reader.observer = observer;
    data.pages.forEach((_item, index) => {
      const figure = document.createElement("figure");
      figure.className = "mangaPage";
      figure.dataset.index = String(index);
      figure.dataset.state = "idle";
      const img = document.createElement("img");
      img.loading = "lazy";
      img.decoding = "async";
      img.alt = `Page ${index + 1}`;
      img.src = readerPageUrl("original", index);
      const badge = document.createElement("span");
      badge.className = "pageBadge";
      badge.textContent = String(index + 1);
      const toggle = document.createElement("button");
      toggle.type = "button";
      toggle.className = "pageToggle";
      toggle.textContent = "Translate";
      toggle.title = "Translate this page or toggle original / translation";
      toggle.addEventListener("click", () => togglePage(state.reader.pages[index]));
      const loader = document.createElement("div");
      loader.className = "pageLoading";
      loader.innerHTML =
        '<span class="spinner"></span><span>OCR + translation <b class="elapsed">0s</b></span>';
      figure.append(img, loader, badge, toggle);
      container.appendChild(figure);
      const page = {
        index,
        figure,
        img,
        badge,
        toggle,
        original: img.src,
        translated: "",
        state: "idle",
        meta: null,
        showTranslated: false,
      };
      state.reader.pages.push(page);
      observer.observe(figure);
    });
    bindReaderScroll();
  }

  async function loadNeighbors(chapterId) {
    try {
      const response = await fetch(
        `/web/manga/mangadex/chapter/${chapterId}/neighbors`,
        { headers: authHeaders() }
      );
      if (!response.ok) return;
      const data = await response.json();
      if (!state.reader.active || state.reader.chapterId !== chapterId) return;
      state.reader.neighbors = data;
      $("readerPrev").disabled = !data.previous;
      $("readerNext").disabled = !data.next;
      $("readerPrev").title = data.previous
        ? `Chapter ${data.previous.chapter}`
        : "No previous chapter";
      $("readerNext").title = data.next ? `Chapter ${data.next.chapter}` : "No next chapter";
    } catch (_) {
      /* neighbors are optional */
    }
  }

  function bindReaderScroll() {
    if (state.reader.scrollBound) return;
    state.reader.scrollBound = true;
    $("readerPages").addEventListener(
      "scroll",
      () => {
        if (!state.reader.active) return;
        const container = $("readerPages");
        const top = container.getBoundingClientRect().top + 24;
        let current = 0;
        for (const page of state.reader.pages) {
          if (page.figure.getBoundingClientRect().bottom > top) {
            current = page.index;
            break;
          }
        }
        state.reader.currentIndex = current;
        $("readerPage").value = String(current + 1);
      },
      { passive: true }
    );
  }

  function scrollToPage(index) {
    const page = state.reader.pages[Math.max(0, Math.min(index, state.reader.pages.length - 1))];
    if (!page) return;
    state.reader.currentIndex = page.index;
    $("readerPage").value = String(page.index + 1);
    page.figure.scrollIntoView({ block: "start", behavior: "smooth" });
  }

  function evictOldTranslations() {
    const limit = 24;
    while (state.reader.order.length > limit) {
      const index = state.reader.order.shift();
      const page = state.reader.pages[index];
      if (!page || page.state !== "translated") continue;
      if (index === state.reader.currentIndex || page.figure.dataset.visible === "1") {
        state.reader.order.push(index);
        break;
      }
      URL.revokeObjectURL(page.translated);
      page.translated = "";
      page.state = "idle";
      page.showTranslated = false;
      page.figure.dataset.state = "idle";
      page.img.src = page.original;
      page.badge.textContent = String(index + 1);
      page.toggle.textContent = "Translate";
      state.reader.translated = Math.max(0, state.reader.translated - 1);
    }
    updateReaderProgress();
  }

  function enqueuePage(index) {
    const page = state.reader.pages[index];
    if (!page || page.state !== "idle") return;
    if (state.reader.queue.includes(index)) return;
    state.reader.queue.push(index);
    pumpReader();
  }

  function pumpReader() {
    if (!state.reader.active) return;
    while (state.reader.running < 1 && state.reader.queue.length) {
      const index = state.reader.queue.shift();
      const page = state.reader.pages[index];
      if (!page || page.state !== "idle") continue;
      state.reader.running += 1;
      translatePage(page).finally(() => {
        state.reader.running -= 1;
        if (state.reader.running === 0 && state.reader.queue.length === 0) {
          stopReaderTimer();
          updateReaderProgress();
        }
        pumpReader();
      });
    }
  }

  async function translatePage(page) {
    if (!state.reader.active) return;
    const chapterId = state.reader.chapterId;
    const started = Date.now();
    state.reader.progress.activeIndex = page.index;
    page.state = "loading";
    page.figure.dataset.state = "loading";
    page.badge.textContent = "…";
    const elapsedEl = page.figure.querySelector(".pageLoading .elapsed");
    if (elapsedEl) elapsedEl.textContent = "0s";
    startReaderTimer();
    setReaderActivity(`Page ${page.index + 1} · OCR + translation…`, true);
    readerLog(`Page ${page.index + 1}: translating`);
    if (!state.reader.controller) state.reader.controller = new AbortController();
    const params = new URLSearchParams({
      sourceLang: state.settings.sourceLang,
      targetLang: state.settings.targetLang,
      format: "jpeg",
    });
    try {
      const response = await fetch(
        `/web/manga/mangadex/page/${chapterId}/${page.index}?${params}`,
        { signal: state.reader.controller.signal, headers: authHeaders(), cache: "no-store" }
      );
      if (!response.ok) {
        let message = `HTTP ${response.status}`;
        try {
          const body = await response.json();
          message = body.error || message;
        } catch (_) {
          /* not JSON */
        }
        throw new Error(message);
      }
      const blob = await response.blob();
      // The user may have changed chapter while the response was in flight;
      // never attach a blob to a page that is no longer in the reader.
      if (!state.reader.active || state.reader.chapterId !== chapterId) return;
      const url = URL.createObjectURL(blob);
      let meta = null;
      try {
        const encoded = response.headers.get("X-PageGlyph-Meta") || "";
        meta = encoded ? JSON.parse(atob(encoded)) : null;
      } catch (_) {
        meta = null;
      }
      if (page.translated) URL.revokeObjectURL(page.translated);
      page.translated = url;
      page.meta = meta;
      page.state = "translated";
      page.showTranslated = true;
      page.img.src = url;
      page.figure.dataset.state = "translated";
      page.badge.textContent = String(page.index + 1);
      page.toggle.textContent = "Translated";
      state.reader.translated += 1;
      state.reader.order.push(page.index);
      evictOldTranslations();
      stopReaderTimer();
      const elapsed = Math.round((Date.now() - started) / 1000);
      const timings = (meta && meta.timings) || {};
      setReaderActivity(
        `Page ${page.index + 1}: translated in ${elapsed}s`,
        false
      );
      readerLog(
        `Page ${page.index + 1}: done in ${elapsed}s ` +
          `(OCR ${formatMs(timings.ocr_ms)} / translate ${formatMs(timings.translate_ms)} / ` +
          `render ${formatMs(timings.render_ms)}), groups ${(meta && meta.groups) ?? "?"}`
      );
      setReaderProgress(
        state.reader.translated,
        state.reader.pages.length,
        false
      );
    } catch (error) {
      if (error.name === "AbortError") {
        page.state = "idle";
        page.figure.dataset.state = "idle";
        page.badge.textContent = String(page.index + 1);
        page.toggle.textContent = "Translate";
        stopReaderTimer();
        setReaderActivity("Cancelled", false);
        readerLog(`Page ${page.index + 1}: cancelled`);
      } else {
        page.state = "error";
        page.figure.dataset.state = "error";
        page.badge.textContent = "!";
        page.toggle.textContent = "Retry";
        stopReaderTimer();
        setReaderActivity(`Page ${page.index + 1} failed`, false);
        readerLog(`Page ${page.index + 1}: failed — ${error.message}`);
        $("readerLog").hidden = false;
        toast(`Page ${page.index + 1}: ${error.message}`, true);
      }
    }
  }

  function updateReaderProgress() {
    const total = state.reader.pages.length;
    if (!total) return;
    $("readerStatus").textContent = `${state.reader.translated} / ${total} translated`;
    setReaderProgress(state.reader.translated, total, false);
  }

  function togglePage(page) {
    if (!page) return;
    if (page.state === "idle" || page.state === "error") {
      page.state = "idle";
      page.figure.dataset.state = "idle";
      page.toggle.textContent = "…";
      enqueuePage(page.index);
      return;
    }
    if (page.state !== "translated") return;
    page.showTranslated = !page.showTranslated;
    page.img.src = page.showTranslated ? page.translated : page.original;
    page.toggle.textContent = page.showTranslated ? "Translated" : "Original";
  }

  function showAllOriginal() {
    state.reader.auto = false;
    state.reader.queue = [];
    if (state.reader.controller) {
      state.reader.controller.abort();
      state.reader.controller = null;
    }
    for (const page of state.reader.pages) {
      if (page.state !== "translated") continue;
      page.showTranslated = false;
      page.img.src = page.original;
      page.toggle.textContent = "Original";
    }
    stopReaderTimer();
    setReaderActivity("Original", false);
    readerLog("Showing original");
  }

  function showAllTranslated() {
    for (const page of state.reader.pages) {
      if (page.state !== "translated") continue;
      page.showTranslated = true;
      page.img.src = page.translated;
      page.toggle.textContent = "Translated";
    }
    setReaderActivity("Showing translations", false);
    readerLog("Showing translations");
  }

  function cancelReader() {
    state.reader.auto = false;
    state.reader.queue = [];
    if (state.reader.controller) {
      state.reader.controller.abort();
      state.reader.controller = null;
    }
    for (const page of state.reader.pages) {
      if (page.state === "loading") {
        page.state = "idle";
        page.figure.dataset.state = "idle";
        page.badge.textContent = String(page.index + 1);
      }
    }
    stopReaderTimer();
    setReaderActivity("Cancelled", false);
    readerLog("Cancelled");
    setReaderProgress(state.reader.translated, state.reader.pages.length, false);
  }

  function retranslateReader() {
    cancelReader();
    for (const page of state.reader.pages) {
      if (page.translated) {
        URL.revokeObjectURL(page.translated);
        page.translated = "";
      }
      page.state = "idle";
      page.showTranslated = false;
      page.figure.dataset.state = "idle";
      page.img.src = page.original;
      page.badge.textContent = String(page.index + 1);
      page.toggle.textContent = "Original";
    }
    state.reader.translated = 0;
    state.reader.order = [];
    updateReaderProgress();
    readerLog("Re-translate requested");
    setReaderProgress(0, state.reader.pages.length, true);
    setReaderActivity("Re-translating…", true);
    state.reader.auto = true;
    state.reader.controller = new AbortController();
    queueVisiblePages();
  }

  function queueVisiblePages() {
    if (!state.reader.active) return;
    if (!state.reader.controller) state.reader.controller = new AbortController();
    const container = $("readerPages").getBoundingClientRect();
    let first = -1;
    state.reader.pages.forEach((page, index) => {
      const rect = page.figure.getBoundingClientRect();
      if (rect.height < 20) return;
      if (rect.bottom > container.top - 1200 && rect.top < container.bottom + 1200) {
        if (first < 0) first = index;
        enqueuePage(index);
      }
    });
    if (first >= 0) {
      enqueuePage(first + 1);
      enqueuePage(first + 2);
    } else {
      // Before lazy images have layout, prefetch only the first few pages.
      for (let index = 0; index < Math.min(3, state.reader.pages.length); index += 1) {
        enqueuePage(index);
      }
    }
  }

  function closeReader() {
    if (state.reader.observer) {
      state.reader.observer.disconnect();
      state.reader.observer = null;
    }
    if (state.reader.controller) {
      state.reader.controller.abort();
      state.reader.controller = null;
    }
    for (const page of state.reader.pages) {
      if (page.translated) URL.revokeObjectURL(page.translated);
    }
    state.reader.active = false;
    state.reader.chapterId = "";
    state.reader.data = null;
    state.reader.pages = [];
    state.reader.queue = [];
    state.reader.running = 0;
    state.reader.auto = false;
    state.reader.translated = 0;
    state.reader.order = [];
    state.reader.currentIndex = 0;
    state.reader.neighbors = { previous: null, next: null };
    state.reader.mode = "chapter";
    state.reader.mangaId = "";
    state.reader.list = null;
    state.reader.listLang = "en";
    stopReaderTimer();
    state.reader.log = [];
    $("readerLogLines").textContent = "";
    $("readerLog").hidden = true;
    setReaderProgress(0, 0, false);
    setReaderActivity("Idle", false);
    $("readerPrev").disabled = true;
    $("readerNext").disabled = true;
    $("readerChaptersButton").hidden = true;
    $("reader").dataset.mode = "chapter";
    $("reader").hidden = true;
    $("readerPages").hidden = false;
    $("readerList").hidden = true;
    $("readerPages").innerHTML = "";
    $("readerChapters").innerHTML = "";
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
          stopBusy("Translated");
        } else if (data.stage === "cancelled") {
          stopBusy("Cancelled");
        } else if (data.stage === "error") {
          stopBusy(data.text || "Translation failed", "error");
        } else if (data.stage === "original") {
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
        stopBusy(`Translated ${data.texts || 0} text, ${data.images || 0} images`);
        $("cancel").hidden = true;
        break;
      case "pg-reverted":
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
  $("readerTranslate").addEventListener("click", translate);
  $("readerOriginal").addEventListener("click", revert);
  $("readerTranslated").addEventListener("click", showAllTranslated);
  $("readerLogToggle").addEventListener("click", () => {
    $("readerLog").hidden = !$("readerLog").hidden;
    if (!$("readerLog").hidden) $("readerLog").scrollTop = $("readerLog").scrollHeight;
  });
  $("readerChaptersButton").addEventListener("click", () => {
    if (state.reader.mode !== "chapter" || !state.reader.mangaId) return;
    openManga(
      state.reader.mangaId,
      (state.reader.data && state.reader.data.translatedLanguage) ||
        state.reader.listLang ||
        "en"
    );
  });
  $("readerListLang").addEventListener("change", () => {
    if (state.reader.mode === "list" && state.reader.mangaId) {
      openManga(state.reader.mangaId, $("readerListLang").value);
    }
  });
  $("readerPrev").addEventListener("click", () => {
    const previous = state.reader.neighbors.previous;
    if (previous) load(`https://mangadex.org/chapter/${previous.id}`);
  });
  $("readerNext").addEventListener("click", () => {
    const next = state.reader.neighbors.next;
    if (next) load(`https://mangadex.org/chapter/${next.id}`);
  });
  $("readerPage").addEventListener("change", () => {
    const value = Math.max(1, Number($("readerPage").value) || 1);
    scrollToPage(value - 1);
  });
  document.addEventListener("keydown", (event) => {
    if (!state.reader.active) return;
    const tag = (event.target && event.target.tagName || "").toLowerCase();
    if (["input", "select", "textarea"].includes(tag)) return;
    if (event.key === "PageDown") {
      event.preventDefault();
      scrollToPage(state.reader.currentIndex + 1);
    } else if (event.key === "PageUp") {
      event.preventDefault();
      scrollToPage(state.reader.currentIndex - 1);
    } else if (event.key === "Home") {
      event.preventDefault();
      scrollToPage(0);
    } else if (event.key === "End") {
      event.preventDefault();
      scrollToPage(state.reader.pages.length - 1);
    }
  });
  $("readerRetranslate").addEventListener("click", retranslateReader);
  $("readerSource").addEventListener("change", () => {
    state.settings.sourceLang = $("readerSource").value;
    $("sourceLang").value = state.settings.sourceLang;
    persistSettings();
    toast("Re-translate to apply the new source language.");
  });
  $("readerTarget").addEventListener("change", () => {
    state.settings.targetLang = $("readerTarget").value;
    $("targetLang").value = state.settings.targetLang;
    persistSettings();
    toast("Re-translate to apply the new target language.");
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
    if ($("readerSource").options.length) $("readerSource").value = settings.sourceLang;
    if ($("readerTarget").options.length) $("readerTarget").value = settings.targetLang;
    $("displayMode").value = settings.displayMode;
    $("translateText").checked = settings.translateText;
    $("translateImages").checked = settings.translateImages;
    $("translateCanvas").checked = settings.translateCanvas;
    $("translateSvg").checked = settings.translateSvg;
    $("autoDynamic").checked = settings.autoDynamic;
    $("autoTranslate").checked = settings.autoTranslate;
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
    $("readerSource").value = state.settings.sourceLang;
    $("readerTarget").value = state.settings.targetLang;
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
    fillSelect($("readerSource"), state.config.sourceLangs || [], true);
    fillSelect($("readerTarget"), state.config.targetLangs || [], false);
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
