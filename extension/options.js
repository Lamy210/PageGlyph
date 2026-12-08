(async function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const S = PageGlyphShared;

  function fill(settings) {
    $("serverUrl").value = settings.serverUrl;
    $("token").value = settings.token || "";
    $("sourceLang").value = settings.sourceLang;
    $("targetLang").value = settings.targetLang;
    $("displayMode").value = settings.displayMode;
    $("translateText").checked = settings.translateText;
    $("translateImages").checked = settings.translateImages;
    $("translateCanvas").checked = settings.translateCanvas;
    $("translateSvg").checked = settings.translateSvg;
    $("lazyTranslate").checked = Boolean(settings.lazyTranslate);
    $("minImageSize").value = settings.minImageSize;
    $("autoTranslateSites").value = (settings.autoTranslateSites || []).join("\n");
  }

  function collect() {
    return {
      serverUrl: $("serverUrl").value.trim() || "http://127.0.0.1:51042",
      token: $("token").value.trim(),
      sourceLang: $("sourceLang").value,
      targetLang: $("targetLang").value,
      displayMode: $("displayMode").value,
      translateText: $("translateText").checked,
      translateImages: $("translateImages").checked,
      translateCanvas: $("translateCanvas").checked,
      translateSvg: $("translateSvg").checked,
      lazyTranslate: $("lazyTranslate").checked,
      minImageSize: Math.max(16, Number($("minImageSize").value) || 100),
      autoTranslateSites: $("autoTranslateSites")
        .value.split(/\n+/)
        .map((line) => line.trim().replace(/^https?:\/\//, "").replace(/\/.*$/, ""))
        .filter(Boolean),
    };
  }

  const settings = await S.getSettings();
  fill(settings);
  try {
    $("version").textContent = chrome.runtime.getManifest().version;
  } catch (_) {
    /* ignore */
  }

  function status(id, text, ok) {
    $(id).textContent = text;
    $(id).className = `status ${ok ? "ok" : "error"}`;
  }

  $("form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const values = collect();
    await S.saveSettings(values);
    status("saveStatus", "Saved.", true);
    setTimeout(() => (($("saveStatus").textContent = "")), 2500);
  });

  $("test").addEventListener("click", async () => {
    status("testStatus", "Connecting…", true);
    try {
      const current = { ...(await S.getSettings()), ...collect() };
      const result = await S.health(current);
      status("testStatus", `Connected: ${result.translation} + ${result.ocr}`, true);
    } catch (error) {
      status("testStatus", String(error.message || error), false);
    }
  });

  $("grant").addEventListener("click", async () => {
    try {
      const granted = await chrome.permissions.request({ origins: ["http://*/*", "https://*/*"] });
      status("grantStatus", granted ? "Granted for this browser." : "Not granted.", granted);
    } catch (error) {
      status("grantStatus", String(error.message || error), false);
    }
  });

  $("pdf").addEventListener("click", () => {
    chrome.tabs.create({ url: chrome.runtime.getURL("pdf.html") });
  });
})();
