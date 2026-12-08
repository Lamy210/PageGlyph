/* End-to-end smoke test against a real Chrome + local PageGlyph server.
 *
 * Prerequisites:
 *   pageglyph serve   (or the server under test on :51042)
 *   npm run build
 *
 * Run: node tests/e2e.mjs
 */
import { chromium } from "playwright";
import { createServer } from "node:http";
import { readFile, mkdtemp, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.dirname(fileURLToPath(import.meta.url));
const extensionPath = path.join(root, "..", "dist", "chrome");
const chromePath = process.env.CHROME_PATH || undefined;
const serverURL = process.env.PAGEGLYPH_URL || "http://127.0.0.1:51042";

const html = `<!doctype html><html lang="ja"><head><meta charset="utf-8"><title>E2E</title>
<style>body{font:20px sans-serif;max-width:700px;margin:2rem}img{width:400px}</style></head>
<body><h1>こんにちは世界</h1>
<p>これはページ翻訳のテストです。ローカルで処理されます。</p>
<p>This English sentence should stay English.</p>
<img id="pic" src="/image.png" alt="manga fixture">
<canvas id="cv" width="300" height="120"></canvas>
<svg width="300" height="80"><text x="10" y="40" font-size="24">こんにちは</text></svg>
<script>
const c=document.getElementById('cv').getContext('2d');c.fillStyle='white';c.fillRect(0,0,300,120);
c.fillStyle='black';c.font='24px sans-serif';c.fillText('こんにちは世界',10,60);
</script></body></html>`;

const testServer = createServer(async (req, res) => {
  if (req.url === "/image.png") {
    const data = await readFile(path.join(root, "..", "..", "fixtures", "manga-ja.png"));
    res.writeHead(200, { "content-type": "image/png" });
    res.end(data);
    return;
  }
  res.writeHead(200, { "content-type": "text/html; charset=utf-8" });
  res.end(html);
});
await new Promise((resolve) => testServer.listen(0, "127.0.0.1", resolve));
const port = testServer.address().port;
const pageURL = `http://127.0.0.1:${port}/`;

const userDataDir = await mkdtemp(path.join(tmpdir(), "pageglyph-e2e-"));
let context;
try {
  context = await chromium.launchPersistentContext(userDataDir, {
    executablePath: chromePath,
    headless: process.env.HEADLESS === "1",
    args: [
      `--disable-extensions-except=${extensionPath}`,
      `--load-extension=${extensionPath}`,
      "--no-first-run",
      "--no-default-browser-check",
    ],
  });
  let workers = context.serviceWorkers();
  if (!workers.length) {
    workers = [await context.waitForEvent("serviceworker", { timeout: 60000 })];
  }
  const extensionId = new URL(workers[0].url()).host;
  console.log("extension", extensionId);

  const page = await context.newPage();
  await page.goto(pageURL, { waitUntil: "load" });

  const ext = await context.newPage();
  await ext.goto(`chrome-extension://${extensionId}/popup.html`);
  await ext.evaluate(async (url) => {
    const tabs = await chrome.tabs.query({});
    for (const tab of tabs) {
      try {
        await chrome.tabs.sendMessage(tab.id, { type: "PG_TRANSLATE_PAGE" });
      } catch (_) {
        /* not a content-script tab */
      }
    }
  }, pageURL);

  await page.waitForFunction(
    () => document.body.innerText.includes("Hello") && document.querySelector("img[data-pg-image]"),
    { timeout: 90000 }
  );
  const body = await page.locator("body").innerText();
  const imageTranslated = await page.locator("img[data-pg-image]").count();
  const canvasOverlay = await page.locator("img.pg-canvas-overlay").count();
  const svgText = await page.locator("svg text").first().textContent();
  console.log({ imageTranslated, canvasOverlay, svgText });
  if (!body.toLowerCase().includes("hello")) throw new Error("page text was not translated");
  if (!imageTranslated) throw new Error("image was not translated");
  if (!canvasOverlay) throw new Error("canvas overlay was not created");
  if (svgText === "こんにちは") throw new Error("SVG text was not translated");

  await ext.evaluate(async () => {
    const tabs = await chrome.tabs.query({});
    for (const tab of tabs) {
      try {
        await chrome.tabs.sendMessage(tab.id, { type: "PG_REVERT_PAGE" });
      } catch (_) {
        /* ignore */
      }
    }
  });
  await page.waitForTimeout(800);
  const reverted = await page.locator("body").innerText();
  if (!reverted.includes("こんにちは世界")) throw new Error("revert did not restore text");
  if (await page.locator("img[data-pg-image]").count()) throw new Error("image was not reverted");
  console.log("PAGE TRANSLATION E2E OK");
} finally {
  if (context) await context.close();
  testServer.close();
  await rm(userDataDir, { recursive: true, force: true });
}
