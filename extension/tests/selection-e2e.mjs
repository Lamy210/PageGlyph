/* Selection-translation popup E2E.
 *
 * Local synthetic site; needs a PageGlyph server with private fetch enabled:
 *   PAGEGLYPH_WEB__ALLOW_PRIVATE_FETCH=true pageglyph serve --port 51044
 */
import { chromium } from "playwright";
import { createServer } from "node:http";

const serverURL = process.env.PAGEGLYPH_URL || "http://127.0.0.1:51044";
const heading = "Welcome to the selection example";

const site = createServer((req, res) => {
  res.writeHead(200, { "content-type": "text/html; charset=utf-8" });
  res.end(`<!doctype html><html lang="en"><meta charset="utf-8">
    <title>Selection translation test</title>
    <h1>${heading}</h1>
    <p>Select part of this sentence to translate it on its own.</p>`);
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
    settings.selectionTranslate = true;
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

  const proxyFrame = () => page.frames().find((frame) => frame.url().includes("/web/proxy"));

  // Select the heading text and trigger the popup.
  await proxyFrame().evaluate((text) => {
    const node = document.querySelector("h1").firstChild;
    const range = document.createRange();
    range.selectNodeContents(node);
    const selection = window.getSelection();
    selection.removeAllRanges();
    selection.addRange(range);
    document.dispatchEvent(new MouseEvent("mouseup", { bubbles: true }));
    void text;
  }, heading);
  await proxyFrame().locator(".pg-select-button").waitFor({ timeout: 15000 });
  await proxyFrame().locator(".pg-select-button").click();
  await proxyFrame()
    .locator(".pg-select-bubble .pg-select-text")
    .filter({ hasText: /[\u3040-\u30ff\u4e00-\u9fff]/ })
    .waitFor({ timeout: 120000 });

  const result = await proxyFrame().evaluate((source) => ({
    bubble: document.querySelector(".pg-select-bubble .pg-select-text")?.textContent || "",
    heading: document.querySelector("h1")?.innerText || "",
    headingUnchanged: (document.querySelector("h1")?.innerText || "").includes(source),
  }), heading);
  console.log(JSON.stringify(result));

  if (!/[\u3040-\u30ff\u4e00-\u9fff]/.test(result.bubble)) {
    throw new Error(`selection bubble is not Japanese: ${JSON.stringify(result.bubble)}`);
  }
  if (!result.headingUnchanged) {
    throw new Error(`heading was changed by selection translation: ${JSON.stringify(result.heading)}`);
  }

  // Escape closes the bubble without touching the page.
  await proxyFrame().locator("body").click({ position: { x: 5, y: 5 } });
  await proxyFrame().evaluate(() => {
    const node = document.querySelector("h1").firstChild;
    const range = document.createRange();
    range.selectNodeContents(node);
    const selection = window.getSelection();
    selection.removeAllRanges();
    selection.addRange(range);
    document.dispatchEvent(new MouseEvent("mouseup", { bubbles: true }));
  });
  await proxyFrame().locator(".pg-select-button").waitFor({ timeout: 15000 });
  await proxyFrame().locator(".pg-select-button").click();
  await proxyFrame()
    .locator(".pg-select-bubble .pg-select-text")
    .filter({ hasText: /[\u3040-\u30ff\u4e00-\u9fff]/ })
    .waitFor({ timeout: 120000 });
  await proxyFrame().locator("h1").click();
  await page.keyboard.press("Escape");
  await page.waitForTimeout(200);
  if ((await proxyFrame().locator(".pg-select-bubble").count()) !== 0) {
    throw new Error("Escape did not close the selection bubble");
  }
} finally {
  await browser.close();
  site.close();
}
