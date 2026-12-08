/* Browser OCR lab: PaddleOCR.js (WASM/WebGPU) vs the Python server. */
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const L = globalThis.PageGlyphLab;
  const state = {
    config: null,
    caps: {},
    file: null,
    width: 0,
    height: 0,
    hasImage: false,
    engine: null,
    backend: "",
    modelMs: 0,
    browser: null,
    browserWallMs: 0,
    server: null,
    heapBefore: 0,
  };

  function log(message) {
    const line = `[${new Date().toLocaleTimeString()}] ${message}`;
    $("log").textContent = `${line}\n${$("log").textContent}`.slice(0, 8000);
  }

  function status(text) {
    $("status").textContent = text;
  }

  function detectSimd() {
    try {
      return WebAssembly.validate(
        new Uint8Array([
          0, 97, 115, 109, 1, 0, 0, 0, 1, 5, 1, 96, 0, 1, 123, 3, 2, 1, 0, 10, 10, 1, 8, 0, 65,
          0, 253, 15, 253, 98, 11,
        ])
      );
    } catch (_) {
      return false;
    }
  }

  async function detectCapabilities() {
    const caps = {
      wasm: typeof WebAssembly === "object",
      simd: detectSimd(),
      threads:
        typeof SharedArrayBuffer !== "undefined" && Boolean(globalThis.crossOriginIsolated),
      webgpu: false,
      f16: false,
      heap: Boolean(performance.memory),
    };
    if (navigator.gpu) {
      try {
        const adapter = await navigator.gpu.requestAdapter();
        if (adapter) {
          caps.webgpu = true;
          caps.f16 = adapter.features.has("shader-f16");
        }
      } catch (_) {
        /* no adapter */
      }
    }
    state.caps = caps;
    renderCaps();
    return caps;
  }

  function renderCaps() {
    const items = [
      ["WASM", state.caps.wasm],
      ["SIMD", state.caps.simd],
      ["Threads", state.caps.threads],
      ["WebGPU", state.caps.webgpu],
      ["shader-f16", state.caps.f16],
      ["JS heap API", state.caps.heap],
    ];
    $("caps").innerHTML = items
      .map(
        ([label, ok]) =>
          `<span class="badge ${ok ? "ok" : "bad"}">${label}: ${ok ? "yes" : "no"}</span>`
      )
      .join("");
  }

  function loadScript(src) {
    return new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = src;
      script.onload = () => resolve();
      script.onerror = () => reject(new Error(`could not load ${src}`));
      document.head.appendChild(script);
    });
  }

  async function setFile(file) {
    state.browser = null;
    state.server = null;
    state.file = file;
    const bitmap = await createImageBitmap(file);
    state.width = bitmap.width;
    state.height = bitmap.height;
    state.hasImage = true;
    const canvas = $("original");
    canvas.width = state.width;
    canvas.height = state.height;
    canvas.getContext("2d").drawImage(bitmap, 0, 0);
    bitmap.close?.();
    $("result").width = state.width;
    $("result").height = state.height;
    $("result").getContext("2d").clearRect(0, 0, state.width, state.height);
    $("browserOut").textContent = "No run yet.";
    $("serverOut").textContent = "No run yet.";
    $("metrics").innerHTML = "";
    status("Image loaded");
    log(`loaded ${file.name || "image"} (${state.width}×${state.height})`);
    updateBackendHint();
  }

  function selectedBackend() {
    const choice = $("backend").value;
    if (choice !== "auto") return choice;
    return L.chooseBackend(state.caps, state.width * state.height);
  }

  function updateBackendHint() {
    if (!state.hasImage) return;
    log(`adaptive router suggests: ${L.chooseBackend(state.caps, state.width * state.height)}`);
  }

  async function ensureEngine() {
    if (state.engine) return state.engine;
    if (!state.config || !state.config.available) {
      throw new Error("Browser OCR vendor is not installed");
    }
    if (!globalThis.PageGlyphPaddleOCR) {
      await loadScript("/web/lab/vendor/paddleocr.js");
    }
    if (!globalThis.PageGlyphPaddleOCR) throw new Error("PaddleOCR.js did not load");
    const base = "/web/lab/vendor";
    let backend = selectedBackend();
    if (backend === "server") backend = "wasm";
    const create = (chosen) =>
      globalThis.PageGlyphPaddleOCR.PaddleOCR.create({
        lang: "ch",
        textDetectionModelName: "PP-OCRv6_small_det",
        textDetectionModelAsset: { url: `${base}/models/PP-OCRv6_small_det.tar` },
        textRecognitionModelName: "PP-OCRv6_small_rec",
        textRecognitionModelAsset: { url: `${base}/models/PP-OCRv6_small_rec.tar` },
        ortOptions: {
          backend: chosen,
          wasmPaths: `${base}/ort/`,
          simd: true,
          numThreads: state.caps.threads ? 2 : 1,
        },
      });
    const started = performance.now();
    status(`Loading models (${backend})…`);
    try {
      state.engine = await create(backend);
    } catch (error) {
      log(`${backend} failed: ${error.message}; retrying with WASM`);
      backend = "wasm";
      state.engine = await create("wasm");
    }
    state.backend = backend;
    state.modelMs = performance.now() - started;
    log(`models ready in ${state.modelMs.toFixed(0)} ms (${backend})`);
    status("Model ready");
    return state.engine;
  }

  async function runBrowserOcr() {
    if (!state.file) {
      status("Choose an image first");
      return;
    }
    state.heapBefore = performance.memory ? performance.memory.usedJSHeapSize : 0;
    try {
      const engine = await ensureEngine();
      status("Running browser OCR…");
      const bitmap = await createImageBitmap(state.file);
      const started = performance.now();
      let result;
      try {
        [result] = await engine.predict(bitmap);
      } finally {
        bitmap.close?.();
      }
      state.browserWallMs = performance.now() - started;
      state.browser = result;
      renderBrowser(result);
      status(`Browser OCR: ${result.items.length} lines`);
      updateMetrics();
    } catch (error) {
      status("Browser OCR failed");
      log(`browser OCR error: ${error.message}`);
      $("browserOut").textContent = String(error.message || error);
    }
  }

  function renderBrowser(result) {
    const metrics = result.metrics || {};
    const lines = result.items || [];
    $("browserOut").textContent =
      `backend: ${state.backend}\n` +
      `det: ${fmt(metrics.detMs)} ms  rec: ${fmt(metrics.recMs)} ms  total: ${fmt(metrics.totalMs)} ms\n` +
      `wall: ${fmt(state.browserWallMs)} ms  model: ${fmt(state.modelMs)} ms\n` +
      `boxes: ${metrics.detectedBoxes ?? lines.length}  recognized: ${metrics.recognizedCount ?? lines.length}\n\n` +
      lines.map((item) => `${item.text}  (${(item.score ?? 0).toFixed(3)})`).join("\n");
  }

  async function runServerOcr() {
    if (!state.file) {
      status("Choose an image first");
      return;
    }
    status("Running server OCR…");
    try {
      const form = new FormData();
      form.append("image", state.file, state.file.name || "image.png");
      form.append("sourceLang", $("sourceLang").value);
      form.append("translate", "false");
      const response = await fetch("/api/v1/diagnostics/image", { method: "POST", body: form });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const body = await response.json();
      state.server = { items: body.ocr || [], timings: body.timings || {}, engine: body.engine };
      $("serverOut").textContent =
        `engine: ${body.engine || "server"}\n` +
        `ocr: ${fmt(body.timings && body.timings.ocr_ms)} ms\n` +
        `lines: ${state.server.items.length}\n\n` +
        state.server.items
          .map((item) => `${item.text}  (${(item.confidence ?? 0).toFixed(3)})`)
          .join("\n");
      status(`Server OCR: ${state.server.items.length} lines`);
      updateMetrics();
    } catch (error) {
      status("Server OCR failed");
      log(`server OCR error: ${error.message}`);
      $("serverOut").textContent = String(error.message || error);
    }
  }

  async function translateAndRender() {
    const source = state.browser || state.server;
    if (!source || !state.hasImage) {
      status("Run OCR first");
      return;
    }
    const items = source.items || [];
    if (!items.length) {
      status("No OCR lines to translate");
      return;
    }
    status("Translating…");
    try {
      const response = await fetch("/api/v1/translate/text", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          texts: items.map((item) => item.text),
          sourceLang: $("sourceLang").value,
          targetLang: $("targetLang").value,
        }),
      });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const body = await response.json();
      renderResult(items, body.translations || []);
      status("Rendered");
      updateMetrics();
    } catch (error) {
      status("Translation failed");
      log(`translation error: ${error.message}`);
    }
  }

  function renderResult(items, translations) {
    const canvas = $("result");
    canvas.width = state.width;
    canvas.height = state.height;
    const ctx = canvas.getContext("2d");
    ctx.drawImage($("original"), 0, 0);
    items.forEach((item, index) => {
      const translation = translations[index];
      if (!translation) return;
      let rect = L.itemRect(item);
      rect = expandVertical(rect, canvas);
      fillBackground(ctx, rect, canvas);
      drawFittedText(ctx, translation, rect);
    });
  }

  function expandVertical(rect, canvas) {
    if (rect.height <= rect.width * 1.5) return rect;
    const width = Math.min(canvas.width - rect.x, Math.max(rect.width * 4, rect.height * 0.7));
    return {
      x: Math.max(0, rect.x + rect.width / 2 - width / 2),
      y: rect.y,
      width,
      height: rect.height,
    };
  }

  function fillBackground(ctx, rect, canvas) {
    const x = Math.max(0, Math.floor(rect.x) - 4);
    const y = Math.max(0, Math.floor(rect.y) - 4);
    const w = Math.min(canvas.width - x, Math.ceil(rect.width) + 8);
    const h = Math.min(canvas.height - y, Math.ceil(rect.height) + 8);
    if (w <= 0 || h <= 0) return;
    let data;
    try {
      data = ctx.getImageData(x, y, w, h).data;
    } catch (_) {
      return;
    }
    const samples = [];
    const stepX = Math.max(1, Math.floor(w / 24));
    const stepY = Math.max(1, Math.floor(h / 24));
    for (let i = 0; i < w; i += stepX) {
      samples.push(pixel(data, w, i, 1), pixel(data, w, i, h - 2));
    }
    for (let j = 0; j < h; j += stepY) {
      samples.push(pixel(data, w, 1, j), pixel(data, w, w - 2, j));
    }
    const colour = medianColour(samples);
    ctx.fillStyle = `rgb(${colour[0]},${colour[1]},${colour[2]})`;
    ctx.fillRect(rect.x, rect.y, rect.width, rect.height);
  }

  function pixel(data, width, x, y) {
    const index = (y * width + x) * 4;
    return [data[index], data[index + 1], data[index + 2]];
  }

  function medianColour(samples) {
    if (!samples.length) return [255, 255, 255];
    const channels = [0, 1, 2].map((channel) =>
      samples.map((sample) => sample[channel]).sort((a, b) => a - b)
    );
    return channels.map((values) => values[Math.floor(values.length / 2)]);
  }

  function drawFittedText(ctx, text, rect) {
    const padding = Math.max(1, Math.min(4, Math.floor(rect.width / 40)));
    const maxWidth = Math.max(1, rect.width - padding * 2);
    const maxHeight = Math.max(1, rect.height - padding * 2);
    let size = Math.max(8, Math.min(48, Math.floor(maxHeight * 0.9)));
    let lines = [];
    for (; size >= 8; size -= 1) {
      ctx.font = `${size}px "Helvetica Neue", Arial, sans-serif`;
      lines = wrap(ctx, text, maxWidth);
      const lineHeight = size * 1.15;
      const widest = Math.max(...lines.map((line) => ctx.measureText(line).width), 0);
      if (lines.length * lineHeight <= maxHeight && widest <= maxWidth) break;
    }
    const lineHeight = size * 1.15;
    const total = lines.length * lineHeight;
    let y = rect.y + Math.max(0, (rect.height - total) / 2);
    ctx.textBaseline = "top";
    ctx.textAlign = "center";
    const x = rect.x + rect.width / 2;
    for (const line of lines) {
      ctx.lineWidth = Math.max(1, size / 12);
      ctx.strokeStyle = "rgba(255,255,255,0.85)";
      ctx.fillStyle = "#111";
      ctx.strokeText(line, x, y);
      ctx.fillText(line, x, y);
      y += lineHeight;
    }
  }

  function wrap(ctx, text, maxWidth) {
    if (text.includes(" ")) {
      const words = text.split(/\s+/);
      const lines = [];
      let current = "";
      for (const word of words) {
        const candidate = current ? `${current} ${word}` : word;
        if (ctx.measureText(candidate).width <= maxWidth || !current) current = candidate;
        else {
          lines.push(current);
          current = word;
        }
      }
      if (current) lines.push(current);
      return lines;
    }
    const chars = Array.from(text);
    const lines = [];
    let current = "";
    for (const char of chars) {
      if (ctx.measureText(current + char).width <= maxWidth || !current) current += char;
      else {
        lines.push(current);
        current = char;
      }
    }
    if (current) lines.push(current);
    return lines;
  }

  function updateMetrics() {
    const reference = $("reference").value;
    const browserText = state.browser ? L.joinItems(state.browser.items) : "";
    const serverText = state.server ? L.joinItems(state.server.items) : "";
    const heapNow = performance.memory ? performance.memory.usedJSHeapSize : 0;
    const heapDelta =
      state.heapBefore && heapNow ? (heapNow - state.heapBefore) / (1024 * 1024) : null;
    const metrics = [
      ["Model load", state.modelMs ? `${state.modelMs.toFixed(0)} ms` : "—"],
      ["Browser OCR", state.browser ? `${state.browserWallMs.toFixed(0)} ms` : "—"],
      ["Browser det/rec", state.browser ? `${fmt(state.browser.metrics?.detMs)} / ${fmt(state.browser.metrics?.recMs)} ms` : "—"],
      ["Server OCR", state.server ? `${fmt(state.server.timings?.ocr_ms)} ms` : "—"],
      ["Browser boxes", state.browser ? String(state.browser.items.length) : "—"],
      ["Server boxes", state.server ? String(state.server.items.length) : "—"],
      ["CER vs reference", reference ? `${L.percent(L.cer(browserText, reference))} / ${L.percent(L.cer(serverText, reference))}` : "—"],
      ["Agreement (browser↔server)", state.server ? L.percent(L.cer(browserText, serverText)) : "—"],
      ["Heap delta", heapDelta == null ? "—" : `${heapDelta.toFixed(1)} MB`],
    ];
    $("metrics").innerHTML = metrics
      .map(
        ([label, value]) =>
          `<div class="metric"><b>${value}</b><span>${label}</span></div>`
      )
      .join("");
  }

  function fmt(value) {
    return value == null ? "—" : Number(value).toFixed(0);
  }

  async function boot() {
    await detectCapabilities();
    try {
      const response = await fetch("/web/lab/config");
      state.config = await response.json();
    } catch (_) {
      state.config = { available: false };
    }
    if (!state.config.available) {
      $("notice").hidden = false;
      $("notice").textContent =
        "Browser OCR vendor is not installed. Run: cd extension && npm install --no-save @paddleocr/paddleocr-js && node scripts/vendor-browser-ocr.mjs";
      $("run").disabled = true;
      $("render").disabled = true;
    } else {
      log("vendor ready");
    }
    $("backend").value = "auto";
  }

  $("file").addEventListener("change", (event) => {
    const file = event.target.files && event.target.files[0];
    if (file) setFile(file).catch((error) => log(`image error: ${error.message}`));
  });
  $("run").addEventListener("click", runBrowserOcr);
  $("server").addEventListener("click", runServerOcr);
  $("render").addEventListener("click", translateAndRender);
  $("reference").addEventListener("input", updateMetrics);
  $("unload").addEventListener("click", () => {
    if (state.engine && typeof state.engine.dispose === "function") {
      try {
        state.engine.dispose();
      } catch (_) {
        /* ignore */
      }
    }
    state.engine = null;
    state.backend = "";
    state.modelMs = 0;
    status("Unloaded");
    log("model reference dropped");
  });

  boot();
})();
