/* Browser OCR lab E2E: PaddleOCR.js (WASM/WebGPU) vs the Python server.
 *
 * Needs the optional vendor bundle:
 *   cd extension && npm install --no-save @paddleocr/paddleocr-js
 *   node scripts/vendor-browser-ocr.mjs
 *
 * Then run a PageGlyph server and:
 *   PAGEGLYPH_URL=http://127.0.0.1:51044 node tests/browser-ocr-lab-e2e.mjs
 */
import { chromium } from "playwright";
import { readFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.dirname(fileURLToPath(import.meta.url));
const serverURL = process.env.PAGEGLYPH_URL || "http://127.0.0.1:51044";
const fixture = path.join(root, "..", "..", "fixtures", "manga-ja.png");
const manifestPath = path.join(root, "..", "..", "fixtures", "ocr-eval.jsonl");

const config = await fetch(`${serverURL}/web/lab/config`).then((r) => r.json()).catch(() => null);
if (!config || !config.available) {
  console.log("skipped; run scripts/vendor-browser-ocr.mjs first");
  process.exit(0);
}

const rows = (await readFile(manifestPath, "utf8"))
  .split("\n")
  .filter(Boolean)
  .map((line) => JSON.parse(line));
const groundTruth = rows.find((row) => row.image.endsWith("manga-ja.png"))?.text || "";

const headless = process.env.PAGEGLYPH_HEADFUL !== "1";
const browser = await chromium.launch({
  headless,
  args: headless ? [] : ["--enable-unsafe-webgpu"],
});
try {
  const page = await browser.newPage();
  page.on("console", (message) => {
    if (message.type() === "error") console.log("PAGE ERROR", message.text());
  });
  await page.goto(`${serverURL}/web/lab`);
  await page.waitForSelector("#caps .badge");
  const capabilityText = await page.locator("#caps").innerText();

  await page.waitForTimeout(800);
  await page.setInputFiles("#file", fixture);
  try {
    await page.waitForFunction(
      () => document.querySelector("#status").textContent === "Image loaded",
      null,
      { timeout: 60000 }
    );
  } catch (error) {
    console.log("IMAGE LOAD FAILED", await page.locator("#status").innerText());
    console.log("LOG", await page.locator("#log").textContent());
    throw error;
  }

  await page.click("#run");
  await page.waitForFunction(
    () => document.querySelector("#status").textContent.startsWith("Browser OCR"),
    null,
    { timeout: 240000 }
  );
  const browserOut = await page.locator("#browserOut").innerText();

  await page.click("#server");
  await page.waitForFunction(
    () => document.querySelector("#status").textContent.startsWith("Server OCR"),
    null,
    { timeout: 120000 }
  );
  const serverOut = await page.locator("#serverOut").innerText();

  if (groundTruth) await page.fill("#reference", groundTruth);
  await page.click("#render");
  try {
    await page.waitForFunction(
      () => document.querySelector("#status").textContent === "Rendered",
      null,
      { timeout: 120000 }
    );
  } catch (error) {
    console.log("RENDER FAILED", await page.locator("#status").innerText());
    console.log("LOG", await page.locator("#log").textContent());
    throw error;
  }
  const metricsText = await page.locator("#metrics").innerText();
  const logText = await page.locator("#log").innerText();

  console.log(
    JSON.stringify(
      {
        capabilities: capabilityText,
        browser: browserOut,
        server: serverOut,
        metrics: metricsText,
        log: logText.split("\n").slice(0, 8),
      },
      null,
      2
    )
  );
} finally {
  await browser.close();
}
