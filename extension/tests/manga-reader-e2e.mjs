/* Manual MangaDex chapter reader E2E.
 *
 *   PAGEGLYPH_MANGA_URL='https://mangadex.org/chapter/...' \
 *   PAGEGLYPH_URL=http://127.0.0.1:51044 node tests/manga-reader-e2e.mjs
 *
 * The URL is supplied by the caller and is never stored in the repository.
 */
import { chromium } from "playwright";

const mangaURL = process.env.PAGEGLYPH_MANGA_URL;
if (!mangaURL) {
  console.log("skipped; set PAGEGLYPH_MANGA_URL to a MangaDex chapter URL");
  process.exit(0);
}
const serverURL = process.env.PAGEGLYPH_URL || "http://127.0.0.1:51044";

const browser = await chromium.launch({ headless: true });
try {
  const page = await browser.newPage();
  page.on("pageerror", (error) => console.log("PAGE ERROR", error.message));
  await page.goto(`${serverURL}/web`);
  await page.fill("#url", mangaURL);
  await page.click("#go");

  await page.waitForSelector("#reader:not([hidden])", { timeout: 60000 });
  await page.waitForFunction(
    () => document.querySelector("#readerTitle").textContent !== "Loading chapter…",
    null,
    { timeout: 60000 }
  );
  const title = await page.locator("#readerTitle").innerText();
  const pages = await page.locator(".mangaPage").count();
  if (pages < 1) throw new Error("no pages rendered");

  const first = page.locator(".mangaPage").first();
  await page.waitForFunction(
    () => {
      const img = document.querySelector(".mangaPage img");
      return img && img.naturalWidth > 0;
    },
    null,
    { timeout: 60000 }
  );

  await page.click("#readerTranslate");
  await page.waitForFunction(
    () => document.querySelector(".mangaPage").dataset.state === "translated",
    null,
    { timeout: 240000 }
  );
  const translatedSrc = await first.locator("img").getAttribute("src");
  if (!translatedSrc || !translatedSrc.startsWith("blob:")) {
    throw new Error("translated page is not a blob URL");
  }
  await page.click("#cancel");

  await first.locator(".pageToggle").click();
  const originalSrc = await first.locator("img").getAttribute("src");
  if (!originalSrc || !originalSrc.includes("/web/manga/mangadex/original/")) {
    throw new Error("original page did not restore");
  }
  await first.locator(".pageToggle").click();
  const translatedAgain = await first.locator("img").getAttribute("src");
  if (!translatedAgain || !translatedAgain.startsWith("blob:")) {
    throw new Error("translated page did not restore");
  }

  await page.click("#readerOriginal");
  const afterAllOriginal = await first.locator("img").getAttribute("src");
  if (!afterAllOriginal || !afterAllOriginal.includes("/web/manga/mangadex/original/")) {
    throw new Error("Original did not restore all pages");
  }

  console.log(
    JSON.stringify({ title, pages, translated: true, originalToggle: true, allOriginal: true })
  );
} finally {
  await browser.close();
}
