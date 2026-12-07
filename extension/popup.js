(async function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const settings = await PageGlyphShared.getSettings();

  function fill(settings) {
    $("source").value = settings.sourceLang;
    $("target").value = settings.targetLang;
    $("text").checked = settings.translateText;
    $("images").checked = settings.translateImages;
    $("canvas").checked = settings.translateCanvas;
    $("svg").checked = settings.translateSvg;
    $("mode").value = settings.displayMode;
  }

  function collect() {
    return {
      sourceLang: $("source").value,
      targetLang: $("target").value,
      translateText: $("text").checked,
      translateImages: $("images").checked,
      translateCanvas: $("canvas").checked,
      translateSvg: $("svg").checked,
      displayMode: $("mode").value,
    };
  }

  function status(text, kind) {
    $("status").textContent = text || "";
    $("status").className = `status ${kind || ""}`;
  }

  async function activeTab() {
    const tabs = await chrome.tabs.query({ active: true, currentWindow: true });
    return tabs[0];
  }

  async function send(message) {
    return new Promise((resolve) => {
      chrome.runtime.sendMessage(message, (response) => {
        if (chrome.runtime.lastError) resolve({ ok: false, error: chrome.runtime.lastError.message });
        else resolve(response || { ok: false, error: "no response" });
      });
    });
  }

  async function health() {
    const response = await send({ type: "PG_HEALTH" });
    if (response.ok) {
      const h = response.health;
      $("server").textContent = `${h.translation} · ${h.ocr}`;
      $("server").className = "status ok";
    } else {
      $("server").textContent = "server offline";
      $("server").className = "status error";
      status("Start PageGlyph with `pageglyph serve`.", "error");
    }
  }

  fill(settings);
  health();

  for (const id of ["source", "target", "text", "images", "canvas", "svg", "mode"]) {
    $(id).addEventListener("change", async () => {
      await PageGlyphShared.saveSettings(collect());
    });
  }

  $("translate").addEventListener("click", async () => {
    await PageGlyphShared.saveSettings(collect());
    const tab = await activeTab();
    if (!tab || !tab.id) return;
    $("translate").disabled = true;
    status("Translating…");
    try {
      await chrome.tabs.sendMessage(tab.id, { type: "PG_TRANSLATE_PAGE" });
      status("Started. Watch the page.", "ok");
    } catch (error) {
      status(`Cannot translate this page: ${error.message || error}`, "error");
    } finally {
      $("translate").disabled = false;
    }
  });

  $("revert").addEventListener("click", async () => {
    const tab = await activeTab();
    if (!tab || !tab.id) return;
    try {
      await chrome.tabs.sendMessage(tab.id, { type: "PG_REVERT_PAGE" });
      status("Original restored.", "ok");
    } catch (error) {
      status(String(error.message || error), "error");
    }
  });

  $("options").addEventListener("click", (event) => {
    event.preventDefault();
    chrome.runtime.openOptionsPage();
  });
})();
