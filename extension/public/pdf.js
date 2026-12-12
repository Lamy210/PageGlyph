(async function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const settings = await PageGlyphShared.getSettings();
  $("source").value = settings.sourceLang;
  $("target").value = settings.targetLang;

  $("go").addEventListener("click", async () => {
    const file = $("file").files[0];
    if (!file) {
      $("status").textContent = "Choose a PDF first.";
      $("status").className = "status error";
      return;
    }
    $("go").disabled = true;
    $("status").className = "status";
    $("status").textContent = "Translating pages locally…";
    const body = new FormData();
    body.append("file", file);
    body.append("sourceLang", $("source").value);
    body.append("targetLang", $("target").value);
    try {
      const response = await PageGlyphShared.apiFetch(settings, "/api/v1/translate/pdf", {
        method: "POST",
        body,
      });
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      $("download").href = url;
      $("download").hidden = false;
      const view = $("view");
      view.src = url;
      view.hidden = false;
      const pages = response.headers.get("X-PageGlyph-Pages") || "";
      $("status").textContent = `Done${pages ? `: ${pages} pages` : ""}.`;
      $("status").className = "status ok";
    } catch (error) {
      $("status").textContent = String(error.message || error);
      $("status").className = "status error";
    } finally {
      $("go").disabled = false;
    }
  });
})();
