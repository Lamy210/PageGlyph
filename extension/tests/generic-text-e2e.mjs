/* Generic English text page -> Japanese E2E.
 *
 * Local synthetic site; needs a PageGlyph server with private fetch enabled:
 *   PAGEGLYPH_WEB__ALLOW_PRIVATE_FETCH=true pageglyph serve --port 51044
 */
import { chromium } from "playwright";
import { createServer } from "node:http";

const serverURL = process.env.PAGEGLYPH_URL || "http://127.0.0.1:51044";
const site = createServer((req, res) => {
  res.writeHead(200, { "content-type": "text/html; charset=utf-8" });
  if (req.url === "/second") {
    res.end(`<!doctype html><html lang="en"><meta charset="utf-8">
      <h1>Second English page</h1><p>This page is also translated.</p>`);
    return;
  }
  res.end(`<!doctype html><html lang="en"><meta charset="utf-8">
    <title>Generic text test</title>
    <h1>Welcome to the example article</h1>
    <p>This is a general English text page used to verify generic translation.</p>
    <p>It should become Japanese after pressing Translate.</p>
    <a id="next" href="/second">Next page</a>`);
});
await new Promise((resolve) => site.listen(0, "127.0.0.1", resolve));
const siteURL = `http://127.0.0.1:${site.address().port}/`;

const browser = await chromium.launch({ headless: true });
try {
  const page = await browser.newPage({ viewport: { width: 1280, height: 800 } });
  page.on("pageerror", (error) => console.log("PAGE ERROR", error.message));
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
  const source = await page.inputValue("#sourceLang");
  const target = await page.inputValue("#targetLang");

  function proxyFrame() {
    return page.frames().find((frame) => frame.url().includes("/web/proxy"));
  }
  async function waitHeading(predicate, timeout) {
    const deadline = Date.now() + (timeout || 180000);
    let last = "";
    while (Date.now() < deadline) {
      const frame = proxyFrame();
      if (frame) {
        try {
          last = await frame.locator("h1").innerText({ timeout: 1000 });
        } catch (_) {
          last = "";
        }
      }
      if (predicate(last)) return last;
      await new Promise((resolve) => setTimeout(resolve, 500));
    }
    throw new Error(`timeout waiting for heading; last=${JSON.stringify(last)}`);
  }

  await page.click("#translate");
  const translated = await waitHeading((text) =>
    /[\u3040-\u30ff\u4e00-\u9fff]/.test(text)
  );
  await page.click("#original");
  await waitHeading((text) => text.includes("Welcome"), 60000);
  console.log(JSON.stringify({ source, target, translated, restored: true }));
} finally {
  await browser.close();
  site.close();
}
