/* Manual WebLLM check (downloads a ~300 MB model, needs WebGPU).
 *
 *   PAGEGLYPH_WEBLLM_E2E=1 node tests/webllm-e2e.mjs
 */
import { chromium } from "playwright";
import { mkdtemp, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

if (!process.env.PAGEGLYPH_WEBLLM_E2E) {
  console.log("skipped; set PAGEGLYPH_WEBLLM_E2E=1 to run");
  process.exit(0);
}

const root = path.dirname(fileURLToPath(import.meta.url));
const extensionPath = path.join(root, "..", "dist", "chrome");
const userDataDir = await mkdtemp(path.join(tmpdir(), "pageglyph-webllm-"));
let context;
try {
  context = await chromium.launchPersistentContext(userDataDir, {
    headless: false,
    args: [
      `--disable-extensions-except=${extensionPath}`,
      `--load-extension=${extensionPath}`,
      "--enable-unsafe-webgpu",
      "--no-first-run",
      "--no-default-browser-check",
    ],
  });
  let workers = context.serviceWorkers();
  if (!workers.length) workers = [await context.waitForEvent("serviceworker", { timeout: 60000 })];
  const id = new URL(workers[0].url()).host;
  const page = await context.newPage();
  await page.goto(`chrome-extension://${id}/options.html`);
  await page.evaluate(async () => {
    await chrome.storage.sync.set({
      serverUrl: "http://127.0.0.1:51042",
      sourceLang: "ja",
      targetLang: "en",
      browserBackend: "webllm",
      browserModel: "Qwen2.5-0.5B-Instruct-q4f16_1-MLC",
      browserConsent: true,
    });
    await chrome.runtime.sendMessage({ type: "PG_BROWSER_AI_LOAD" });
  });
  let progress = {};
  const deadline = Date.now() + 8 * 60 * 1000;
  while (Date.now() < deadline) {
    progress = await page.evaluate(async () => {
      const state = await chrome.runtime.sendMessage({ type: "PG_BROWSER_AI_STATUS" });
      return (state && state.progress) || {};
    });
    console.log("progress", JSON.stringify(progress));
    if (progress.state === "ready" || progress.state === "error") break;
    await new Promise((resolve) => setTimeout(resolve, 5000));
  }
  if (progress.state !== "ready") throw new Error(`model not ready: ${JSON.stringify(progress)}`);
  const result = await page.evaluate(async () => {
    return await chrome.runtime.sendMessage({
      type: "PG_TRANSLATE_TEXT",
      texts: ["こんにちは世界。今日はいい天気ですね。"],
      sourceLang: "ja",
      targetLang: "en",
    });
  });
  console.log("WEBLLM RESULT", JSON.stringify(result));
  if (!result || !result.ok || !result.translations || !result.translations[0]) {
    throw new Error("no translation");
  }
} finally {
  if (context) await context.close();
  await rm(userDataDir, { recursive: true, force: true });
}
