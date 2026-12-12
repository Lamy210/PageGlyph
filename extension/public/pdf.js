(async function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const settings = await PageGlyphShared.getSettings();
  $("source").value = settings.sourceLang;
  $("target").value = settings.targetLang;

  // Task 20: Auto-load PDF from query parameter (context menu / action click)
  const params = new URLSearchParams(location.search);
  const fileParam = params.get("file");
  const sourceParam = params.get("source");
  const targetParam = params.get("target");
  if (sourceParam) $("source").value = sourceParam;
  if (targetParam) $("target").value = targetParam;

  async function translatePdfBlob(blob, name) {
    $("go").disabled = true;
    $("status").className = "status";
    $("status").textContent = "Translating pages locally…";
    const body = new FormData();
    body.append("file", blob, name || "document.pdf");
    body.append("sourceLang", $("source").value);
    body.append("targetLang", $("target").value);
    try {
      const response = await PageGlyphShared.apiFetch(settings, "/api/v1/translate/pdf", {
        method: "POST",
        body,
      });
      const translatedBlob = await response.blob();
      const url = URL.createObjectURL(translatedBlob);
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
  }

  // If opened via context menu with a file= URL param, fetch and auto-translate
  if (fileParam) {
    try {
      const resp = await fetch(fileParam);
      if (resp.ok) {
        const blob = await resp.blob();
        const name = fileParam.split("/").pop() || "document.pdf";
        await translatePdfBlob(blob, name);
      } else {
        $("status").textContent = `Cannot fetch PDF: HTTP ${resp.status}`;
        $("status").className = "status error";
      }
    } catch (err) {
      $("status").textContent = `Cannot fetch PDF: ${err.message || err}`;
      $("status").className = "status error";
    }
  }

  $("go").addEventListener("click", async () => {
    const file = $("file").files[0];
    if (!file) {
      $("status").textContent = "Choose a PDF first.";
      $("status").className = "status error";
      return;
    }
    await translatePdfBlob(file, file.name);
  });
})();
