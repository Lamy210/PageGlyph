import { cp, mkdir, readFile, rm, writeFile } from "node:fs/promises";
import { existsSync } from "node:fs";
import { build as esbuild } from "esbuild";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.dirname(fileURLToPath(import.meta.url));
const pkg = JSON.parse(await readFile(path.join(root, "package.json"), "utf8"));

const assets = [
  "background.js",
  "content.js",
  "popup.html",
  "popup.js",
  "options.html",
  "options.js",
  "pdf.html",
  "pdf.js",
  "offscreen.html",
  "offscreen.js",
  "ui.css",
  "lib",
  "icons",
];

const common = {
  manifest_version: 3,
  name: "PageGlyph",
  version: pkg.version,
  description:
    "Local-first translation for page text, images, canvas, SVG and scanned PDFs. Nothing leaves your machine without consent.",
  permissions: ["storage", "activeTab", "scripting", "contextMenus"],
  host_permissions: [
    "http://127.0.0.1:51042/*",
    "http://localhost:51042/*",
  ],
  optional_host_permissions: [
    "http://*/*",
    "https://*/*",
    "https://huggingface.co/*",
    "https://*.huggingface.co/*",
    "https://raw.githubusercontent.com/*",
    "https://*.mlc.ai/*",
  ],
  content_security_policy: {
    extension_pages: "script-src 'self' 'wasm-unsafe-eval'; object-src 'self'",
  },
  action: {
    default_title: "Translate with PageGlyph",
    default_popup: "popup.html",
    default_icon: {
      16: "icons/icon16.png",
      32: "icons/icon32.png",
      48: "icons/icon48.png",
      128: "icons/icon128.png",
    },
  },
  icons: {
    16: "icons/icon16.png",
    32: "icons/icon32.png",
    48: "icons/icon48.png",
    128: "icons/icon128.png",
  },
  options_ui: { page: "options.html", open_in_tab: true },
  content_scripts: [
    {
      matches: ["<all_urls>"],
      js: ["lib/shared.js", "content.js"],
      run_at: "document_idle",
      all_frames: true,
      match_about_blank: true,
    },
  ],
};

const chromeManifest = {
  ...common,
  minimum_chrome_version: "120",
  permissions: [...common.permissions, "offscreen"],
  background: { service_worker: "background.js" },
};

const firefoxManifest = {
  ...common,
  background: { scripts: ["lib/shared.js", "background.js"] },
  browser_specific_settings: {
    gecko: {
      id: "pageglyph@lamy210.github.io",
      strict_min_version: "128.0",
    },
  },
};

async function buildWebLLM(out) {
  const target = path.join(out, "vendor", "webllm.js");
  await mkdir(path.dirname(target), { recursive: true });
  try {
    await esbuild({
      entryPoints: [path.join(root, "lib", "webllm-entry.js")],
      bundle: true,
      format: "iife",
      platform: "browser",
      target: ["chrome120", "firefox128"],
      outfile: target,
      minify: true,
      legalComments: "none",
      logLevel: "silent",
    });
  } catch (error) {
    console.warn(`webllm bundle unavailable: ${error.message}`);
    await writeFile(
      target,
      'globalThis.PageGlyphWebLLM={CreateMLCEngine:async()=>{throw new Error("WebLLM bundle was not built")}};\n'
    );
  }
}

async function build(target, manifest) {
  const out = path.join(root, "dist", target);
  await rm(out, { recursive: true, force: true });
  await mkdir(out, { recursive: true });
  for (const asset of assets) {
    const source = path.join(root, asset);
    if (!existsSync(source)) throw new Error(`missing asset: ${asset}`);
    await cp(source, path.join(out, asset), { recursive: true });
  }
  const vendor = path.join(root, "vendor");
  if (existsSync(vendor)) await cp(vendor, path.join(out, "vendor"), { recursive: true });
  await buildWebLLM(out);
  await writeFile(path.join(out, "manifest.json"), JSON.stringify(manifest, null, 2) + "\n");
  console.log(`built ${target}: ${out}`);
}

await build("chrome", chromeManifest);
await build("firefox", firefoxManifest);
