/* Manual WebLLM check for the web UI (downloads a ~250 MB model, needs WebGPU).
 *
 *   PAGEGLYPH_WEBLLM_E2E=1 PAGEGLYPH_URL=http://127.0.0.1:51044 \
 *     node tests/web-ui-webllm-e2e.mjs
 */
import { chromium } from "playwright";
import { createServer } from "node:http";

if (!process.env.PAGEGLYPH_WEBLLM_E2E) {
  console.log("skipped; set PAGEGLYPH_WEBLLM_E2E=1 to run");
  process.exit(0);
}

const serverURL = process.env.PAGEGLYPH_URL || "http://127.0.0.1:51044";
const site = createServer((req, res) => {
  res.writeHead(200, { "content-type": "text/html; charset=utf-8" });
  res.end("<!doctype html><meta charset=utf-8><h1>こんにちは世界</h1><p>今日はいい天気ですね。</p>");
});
await new Promise((resolve) => site.listen(0, "127.0.0.1", resolve));
const siteURL = `http://127.0.0.1:${site.address().port}/`;

const browser = await chromium.launch({ headless: false, args: ["--enable-unsafe-webgpu"] });
try {
  const page = await browser.newPage();
  await page.goto(`${serverURL}/web`);
  await page.click("#panelToggle");
  await page.selectOption("#backend", "webllm");
  await page.fill("#webllmModel", "Qwen2.5-0.5B-Instruct-q4f16_1-MLC");
  await page.check("#browserConsent");
  await page.click("#save");

  await page.fill("#url", siteURL);
  await page.click("#go");
  await page.waitForFunction(() => document.querySelector("#status").textContent === "Ready", {
    timeout: 30000,
  });
  await page.click("#translate");

  const deadline = Date.now() + 8 * 60 * 1000;
  let text = "";
  let frame;
  while (Date.now() < deadline) {
    frame = page.frames().find((item) => item.url().includes("/web/proxy"));
    if (frame) {
      try {
        text = (await frame.locator("h1").textContent({ timeout: 1000 })) || "";
      } catch (_) {
        text = "";
      }
    }
    if (/[A-Za-z]/.test(text) && !text.includes("こんにちは")) break;
    await new Promise((resolve) => setTimeout(resolve, 2000));
  }
  if (!/[A-Za-z]/.test(text)) throw new Error(`no WebLLM translation; last=${text}`);
  console.log("WEB UI WEBLLM OK", text);
} finally {
  await browser.close();
  site.close();
}
