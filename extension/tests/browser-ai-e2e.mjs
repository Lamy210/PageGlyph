/* Verify the browser-backend routing falls back to the local server.
 *
 * Requires a running PageGlyph server on :51042 and `npm run build`.
 * Run: node tests/browser-ai-e2e.mjs
 */
import { chromium } from "playwright";
import { mkdtemp, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.dirname(fileURLToPath(import.meta.url));
const extensionPath = path.join(root, "..", "dist", "chrome");
const userDataDir = await mkdtemp(path.join(tmpdir(), "pageglyph-ai-"));
let context;
try {
  context = await chromium.launchPersistentContext(userDataDir, {
    headless: false,
    args: [
      `--disable-extensions-except=${extensionPath}`,
      `--load-extension=${extensionPath}`,
      "--no-first-run",
      "--no-default-browser-check",
    ],
  });
  let workers = context.serviceWorkers();
  if (!workers.length) workers = [await context.waitForEvent("serviceworker", { timeout: 60000 })];
  const extensionId = new URL(workers[0].url()).host;
  const options = await context.newPage();
  await options.goto(`chrome-extension://${extensionId}/options.html`);

  const result = await options.evaluate(async () => {
    await chrome.storage.sync.set({
      serverUrl: "http://127.0.0.1:51042",
      sourceLang: "ja",
      targetLang: "en",
      browserBackend: "webllm",
      browserModel: "Qwen2.5-1.5B-Instruct-q4f16_1-MLC",
      browserConsent: false,
    });
    return await chrome.runtime.sendMessage({
      type: "PG_TRANSLATE_TEXT",
      texts: ["こんにちは世界"],
      sourceLang: "ja",
      targetLang: "en",
    });
  });
  if (!result || !result.ok) throw new Error(`translation failed: ${JSON.stringify(result)}`);
  if (result.backend !== "server") {
    throw new Error(`expected server fallback, got ${result.backend}`);
  }
  if (!result.translations || !result.translations[0]) {
    throw new Error("no translation returned");
  }
  console.log("BROWSER BACKEND FALLBACK OK", result.backend);
} finally {
  if (context) await context.close();
  await rm(userDataDir, { recursive: true, force: true });
}
