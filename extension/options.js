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
    $("browserBackend").value = settings.browserBackend || "server";
    $("browserModel").value = settings.browserModel || "";
    $("browserConsent").checked = Boolean(settings.browserConsent);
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
      browserBackend: $("browserBackend").value,
      browserModel: $("browserModel").value.trim(),
      browserConsent: $("browserConsent").checked,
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

  $("browserLoad").addEventListener("click", async () => {
    const values = collect();
    await S.saveSettings(values);
    if (!values.browserConsent || values.browserBackend === "server") {
      status("browserStatus", "Choose a browser backend and allow the download first.", false);
      return;
    }
    status("browserStatus", "Requesting model host permission…", true);
    try {
      await chrome.permissions.request({
        origins: [
          "https://huggingface.co/*",
          "https://*.huggingface.co/*",
          "https://raw.githubusercontent.com/*",
          "https://*.mlc.ai/*",
        ],
      });
    } catch (_) {
      /* the user may have denied it; the load below reports the real error */
    }
    status("browserStatus", "Loading model… this can take several minutes.", true);
    const response = await chrome.runtime.sendMessage({ type: "PG_BROWSER_AI_LOAD" });
    status(
      "browserStatus",
      response && response.ok ? "Model loaded." : String((response && response.error) || "load failed"),
      Boolean(response && response.ok)
    );
  });

  $("pdf").addEventListener("click", () => {
    chrome.tabs.create({ url: chrome.runtime.getURL("pdf.html") });
  });
})();
