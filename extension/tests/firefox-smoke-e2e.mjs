/* Firefox smoke E2E for the web UI (not the extension).
 *
 * Playwright's Firefox does not support extensions, so this verifies the
 * browser-like web UI itself in Firefox: proxy load, settings, translation
 * and restore. Needs a server with private fetch enabled and a local model:
 *   PAGEGLYPH_WEB__ALLOW_PRIVATE_FETCH=true PAGEGLYPH_URL=... node tests/firefox-smoke-e2e.mjs
 */
import { firefox } from "playwright";
import { createServer } from "node:http";

const serverURL = process.env.PAGEGLYPH_URL || "http://127.0.0.1:51044";
const site = createServer((req, res) => {
  res.writeHead(200, { "content-type": "text/html; charset=utf-8" });
  res.end(`<!doctype html><html lang="en"><meta charset="utf-8">
    <title>Firefox smoke test</title>
    <h1>Welcome to the Firefox smoke test</h1>
    <p>This English paragraph should become Japanese in Firefox.</p>`);
});
await new Promise((resolve) => site.listen(0, "127.0.0.1", resolve));
const siteURL = `http://127.0.0.1:${site.address().port}/`;

const browser = await firefox.launch({ headless: true });
try {
  const page = await browser.newPage({ viewport: { width: 1280, height: 800 } });
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto(`${serverURL}/web`);
  await page.evaluate(() => {
    const key = "pageglyph.web.settings";
    const settings = JSON.parse(localStorage.getItem(key) || "{}");
    settings.sourceLang = "auto";
    settings.targetLang = "ja";
    settings.autoTranslate = false;
    localStorage.setItem(key, JSON.stringify(settings));
  });
  await page.reload();
  await page.fill("#url", siteURL);
  await page.click("#go");
  await page.waitForFunction(
    () => document.querySelector("#status").textContent === "Ready",
    null,
    { timeout: 60000 }
  );

  function proxyFrame() {
    return page.frames().find((frame) => frame.url().includes("/web/proxy"));
  }
  const frame = proxyFrame();
  if (!frame) throw new Error("proxy frame not found in Firefox");
  const before = await frame.locator("h1").innerText();
  if (!before.includes("Firefox smoke test")) {
    throw new Error(`unexpected heading before translation: ${before}`);
  }

  await page.click("#translate");
  const deadline = Date.now() + 180000;
  let heading = "";
  for (;;) {
    heading = await frame.locator("h1").innerText().catch(() => "");
    if (/[぀-ヿ一-鿿]/.test(heading)) break;
    if (Date.now() > deadline) throw new Error(`translation timed out: ${heading}`);
    await page.waitForTimeout(500);
  }

  await page.click("#original");
  await page.waitForFunction(
    () => document.querySelector("#status").textContent === "Original",
    null,
    { timeout: 60000 }
  );
  const restored = await frame.locator("h1").innerText();
  if (!restored.includes("Firefox smoke test")) {
    throw new Error(`original not restored: ${restored}`);
  }
  if (errors.length) throw new Error(`page errors: ${errors.join("; ")}`);
  console.log(
    JSON.stringify({ browser: "firefox", translated: heading, restored: true })
  );
} finally {
  await browser.close();
  site.close();
}
