/* End-to-end check for the browser-like web UI.
 *
 * Requires a PageGlyph server with private fetch enabled, for example:
 *   PAGEGLYPH_WEB__ALLOW_PRIVATE_FETCH=true \
 *   PAGEGLYPH_SERVER__ALLOW_PRIVATE_IMAGE_FETCH=true \
 *   PAGEGLYPH_TRANSLATE__PROVIDER=ollama \
 *   pageglyph serve --port 51044
 *   PAGEGLYPH_URL=http://127.0.0.1:51044 node tests/web-ui-e2e.mjs
 */
import { chromium } from "playwright";
import { createServer } from "node:http";
import { readFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.dirname(fileURLToPath(import.meta.url));
const serverURL = process.env.PAGEGLYPH_URL || "http://127.0.0.1:51044";
const image = await readFile(path.join(root, "..", "..", "fixtures", "vertical-ja.png"));

const site = createServer(async (req, res) => {
  if (req.url === "/img.png") {
    res.writeHead(200, { "content-type": "image/png" });
    res.end(image);
    return;
  }
  res.writeHead(200, { "content-type": "text/html; charset=utf-8" });
  if (req.url === "/second") {
    res.end(`<!doctype html><meta charset="utf-8"><title>Second</title>
      <h1>二番目のページです</h1><p>リンク遷移のテストです。</p>`);
    return;
  }
  res.end(`<!doctype html><meta charset="utf-8"><title>Web UI E2E</title>
    <style>body{font:18px sans-serif;max-width:640px;margin:2rem}img{width:260px}</style>
    <h1>こんにちは世界</h1>
    <p>これはページ翻訳のテストです。</p>
    <p>This English sentence should stay English.</p>
    <a id="next" href="/second">次のページへ</a>
    <button id="add">Add dynamic text</button>
    <div id="slot"></div>
    <img id="pic" src="/img.png" alt="manga fixture">
    <script>
      document.getElementById("add").addEventListener("click", () => {
        const p = document.createElement("p");
        p.textContent = "動的なテキストです。";
        document.getElementById("slot").appendChild(p);
      });
    </script>`);
});
await new Promise((resolve) => site.listen(0, "127.0.0.1", resolve));
const siteURL = `http://127.0.0.1:${site.address().port}/`;

const browser = await chromium.launch({ headless: true });
try {
  const page = await browser.newPage();
  await page.goto(`${serverURL}/web`);
  await page.fill("#url", siteURL);
  await page.click("#go");

  async function proxyFrame(oldFrame) {
    const deadline = Date.now() + 30000;
    while (Date.now() < deadline) {
      const frame = page.frames().find((item) => item !== oldFrame && item.url().includes("/web/proxy"));
      if (frame) return frame;
      await new Promise((resolve) => setTimeout(resolve, 200));
    }
    throw new Error("proxy frame did not appear");
  }

  async function waitText(frame, selector, predicate, timeout) {
    const deadline = Date.now() + (timeout || 90000);
    let last = "";
    while (Date.now() < deadline) {
      try {
        last = (await frame.locator(selector).first().textContent({ timeout: 1500 })) || "";
      } catch (_) {
        last = "";
      }
      if (predicate(last)) return last;
      await new Promise((resolve) => setTimeout(resolve, 400));
    }
    throw new Error(`timeout waiting for ${selector}; last=${JSON.stringify(last)}`);
  }

  let frame = await proxyFrame(null);
  await waitText(frame, "h1", (text) => text.includes("こんにちは"));
  await page.waitForFunction(() => document.querySelector("#status").textContent === "Ready");

  await page.click("#translate");
  const translated = await waitText(frame, "h1", (text) => /[A-Za-z]/.test(text) && !/こんにちは/.test(text));
  console.log("TRANSLATED", translated);

  await page.click("#original");
  await waitText(frame, "h1", (text) => text.includes("こんにちは"));

  await page.click("#translate");
  await waitText(frame, "h1", (text) => /[A-Za-z]/.test(text));
  // Wait for the full run (including images) so the dynamic observer is active.
  await page.waitForFunction(
    () => document.querySelector("#status").textContent.startsWith("Translated"),
    { timeout: 120000 }
  );

  // Dynamic content added after translation.
  await frame.click("#add");
  await waitText(frame, "#slot p", (text) => /[A-Za-z]/.test(text) && text.trim().length > 0);

  // Image translation goes through the server OCR pipeline.
  const deadline = Date.now() + 90000;
  let imageDone = false;
  while (Date.now() < deadline) {
    imageDone = await frame
      .locator('img[data-pg-image="1"]')
      .count()
      .then((count) => count > 0)
      .catch(() => false);
    if (imageDone) break;
    await new Promise((resolve) => setTimeout(resolve, 1000));
  }
  if (!imageDone) throw new Error("image was not translated");

  // Link navigation is routed through the shell.
  await frame.click("#next");
  await page.waitForFunction(
    () => document.querySelector("#url").value.endsWith("/second"),
    { timeout: 30000 }
  );
  const secondDeadline = Date.now() + 30000;
  while (Date.now() < secondDeadline) {
    frame = page.frames().find((item) => decodeURIComponent(item.url()).includes("/second"));
    if (frame) break;
    await new Promise((resolve) => setTimeout(resolve, 200));
  }
  if (!frame) throw new Error("second page frame did not appear");
  await waitText(frame, "h1", (text) => text.includes("二番目"));
  await page.waitForFunction(() => document.querySelector("#status").textContent === "Ready");
  await page.click("#translate");
  await waitText(frame, "h1", (text) => /[A-Za-z]/.test(text));

  console.log("WEB UI E2E OK");
} finally {
  await browser.close();
  site.close();
}
