/* Manual browser WASM check (downloads an ~80 MB model).
 *
 *   node scripts/vendor-wasm.mjs
 *   PAGEGLYPH_WASM_E2E=1 node tests/wasm-browser-e2e.mjs
 */
import { chromium } from "playwright";
import { createServer } from "node:http";
import { readFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

if (!process.env.PAGEGLYPH_WASM_E2E) {
  console.log("skipped; set PAGEGLYPH_WASM_E2E=1 to run");
  process.exit(0);
}

const root = path.dirname(fileURLToPath(import.meta.url));
const wasmDir = path.join(root, "..", "vendor", "wasm");
const srv = createServer(async (req, res) => {
  if (req.url && req.url.startsWith("/wasm/")) {
    try {
      const name = req.url.slice(6);
      const file = await readFile(path.join(wasmDir, name));
      const type = name.endsWith(".wasm")
        ? "application/wasm"
        : name.endsWith(".mjs") || name.endsWith(".js")
          ? "text/javascript"
          : "application/octet-stream";
      res.writeHead(200, { "content-type": type });
      res.end(file);
      return;
    } catch (_) {
      /* fall through */
    }
  }
  res.writeHead(200, { "content-type": "text/html; charset=utf-8" });
  res.end("<!doctype html><meta charset=utf-8><body>wasm lab</body>");
});
await new Promise((resolve) => srv.listen(0, "127.0.0.1", resolve));
const base = `http://127.0.0.1:${srv.address().port}`;
const browser = await chromium.launch({ headless: true });
try {
  const page = await browser.newPage();
  await page.goto(base + "/");
  await page.addScriptTag({ path: path.join(wasmDir, "transformers.js") });
  const result = await page.evaluate(async (baseUrl) => {
    const { pipeline, env } = globalThis.PageGlyphTransformers;
    env.allowLocalModels = false;
    env.backends.onnx.wasm.wasmPaths = baseUrl + "/wasm/";
    try {
      const translator = await pipeline("translation", "Xenova/opus-mt-ja-en", { dtype: "q8" });
      return await translator("こんにちは世界。今日はいい天気ですね。", { max_length: 128 });
    } catch (error) {
      return { error: String((error && error.message) || error) };
    }
  }, base);
  console.log("BROWSER WASM OK", JSON.stringify(result));
} finally {
  await browser.close();
  srv.close();
}
