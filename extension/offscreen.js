/* Offscreen document: runs optional in-browser translation.
 *
 * The 5.9 MB WebLLM bundle is loaded here only after the user selects a
 * browser backend, so normal server-based use never pays for it.
 */
(function () {
  "use strict";
  const AI = globalThis.PageGlyphBrowserAI;
  let engine = null;
  let engineKey = "";
  let loading = null;
  let progress = { state: "idle" };

  function publish(next) {
    progress = next;
    try {
      chrome.runtime.sendMessage({ type: "PG_AI_PROGRESS", progress }).catch(() => {});
    } catch (_) {
      /* no receiver */
    }
  }

  function loadScript(src) {
    return new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = src;
      script.onload = () => resolve();
      script.onerror = () => reject(new Error(`failed to load ${src}`));
      document.head.appendChild(script);
    });
  }

  async function ensure(engineName, model) {
    const key = `${engineName}:${model}`;
    if (engine && engineKey === key) return engine;
    if (loading) {
      await loading;
      if (engine && engineKey === key) return engine;
    }
    loading = (async () => {
      publish({ state: "loading", engine: engineName, model, text: "Starting…" });
      const onProgress = (item) => {
        publish({
          state: "loading",
          engine: engineName,
          model,
          text: String((item && (item.text || item.message)) || item || ""),
          percent: Number((item && item.progress) || 0),
        });
      };
      if (engineName === "wasm") {
        engine = await AI.loadWasm(model, onProgress);
      } else {
        if (!globalThis.PageGlyphWebLLM) await loadScript("vendor/webllm.js");
        engine = await AI.loadWebLLM(model, onProgress);
      }
      engineKey = key;
      publish({ state: "ready", engine: engineName, model });
    })().finally(() => {
      loading = null;
    });
    await loading;
    return engine;
  }

  chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
    if (!message || message.target !== "offscreen") return false;
    if (message.type === "PG_AI_TRANSLATE") {
      (async () => {
        try {
          const active = await ensure(message.engine, message.model);
          const translations = message.engine === "wasm"
            ? await AI.translateWithWasm(active, message.texts || [])
            : await AI.translateWithWebLLM(
                active,
                message.texts || [],
                message.sourceLang,
                message.targetLang
              );
          sendResponse({ ok: true, translations });
        } catch (error) {
          publish({ state: "error", text: String(error.message || error) });
          sendResponse({ ok: false, error: String(error.message || error) });
        }
      })();
      return true;
    }
    if (message.type === "PG_AI_STATUS") {
      sendResponse({ ok: true, progress });
      return false;
    }
    if (message.type === "PG_AI_LOAD") {
      ensure(message.engine, message.model)
        .then(() => sendResponse({ ok: true }))
        .catch((error) => sendResponse({ ok: false, error: String(error.message || error) }));
      return true;
    }
    if (message.type === "PG_AI_UNLOAD") {
      engine = null;
      engineKey = "";
      progress = { state: "idle" };
      sendResponse({ ok: true });
      return false;
    }
    return false;
  });
})();
