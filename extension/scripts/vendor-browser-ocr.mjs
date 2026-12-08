/* Build the optional PaddleOCR.js browser PoC bundle.
 *
 *   cd extension
 *   npm install --no-save @paddleocr/paddleocr-js
 *   node scripts/vendor-browser-ocr.mjs
 *
 * Outputs to server/src/pageglyph/web/lab/vendor/ (gitignored):
 *   paddleocr.js, ort/*.wasm|mjs, models/*.tar, manifest.json
 */
import { build } from "esbuild";
import { cp, mkdir, rm, stat, writeFile } from "node:fs/promises";
import { existsSync } from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";

const root = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const repo = path.dirname(root);
const out = path.join(repo, "server", "src", "pageglyph", "web", "lab", "vendor");
const require = createRequire(import.meta.url);

if (!existsSync(path.join(root, "node_modules", "@paddleocr", "paddleocr-js"))) {
  console.error(
    "Install the optional dependency first:\n  npm install --no-save @paddleocr/paddleocr-js"
  );
  process.exit(1);
}

await mkdir(path.join(out, "ort"), { recursive: true });
await mkdir(path.join(out, "models"), { recursive: true });

const entry = path.join(root, ".paddleocr-entry.mjs");
await writeFile(
  entry,
  'import { PaddleOCR } from "@paddleocr/paddleocr-js";\n' +
    "globalThis.PageGlyphPaddleOCR = { PaddleOCR };\n"
);

console.log("bundling PaddleOCR.js…");
try {
  await build({
  entryPoints: [entry],
  bundle: true,
  format: "iife",
  platform: "browser",
  target: ["chrome120", "firefox128"],
  outfile: path.join(out, "paddleocr.js"),
  minify: true,
  legalComments: "none",
  logLevel: "warning",
  absWorkingDir: root,
  external: ["fs", "path", "node:fs", "node:path"],
  });
} finally {
  await rm(entry, { force: true });
}

const ort = path.dirname(require.resolve("onnxruntime-web"));
for (const name of [
  "ort-wasm-simd-threaded.wasm",
  "ort-wasm-simd-threaded.mjs",
  "ort-wasm-simd-threaded.jsep.wasm",
  "ort-wasm-simd-threaded.jsep.mjs",
]) {
  const source = path.join(ort, name);
  if (existsSync(source)) await cp(source, path.join(out, "ort", name));
}

const models = [
  ["PP-OCRv6_small_det", "https://paddle-model-ecology.bj.bcebos.com/paddlex/official_inference_model/paddle3.0.0/PP-OCRv6_small_det_onnx_infer.tar"],
  ["PP-OCRv6_small_rec", "https://paddle-model-ecology.bj.bcebos.com/paddlex/official_inference_model/paddle3.0.0/PP-OCRv6_small_rec_onnx_infer.tar"],
];
for (const [name, url] of models) {
  const target = path.join(out, "models", `${name}.tar`);
  if (existsSync(target) && (await stat(target)).size > 1024) {
    console.log(`model already present: ${name}`);
    continue;
  }
  console.log(`downloading ${name}…`);
  const response = await fetch(url);
  if (!response.ok) throw new Error(`${name}: HTTP ${response.status}`);
  await writeFile(target, Buffer.from(await response.arrayBuffer()));
}

const manifest = {
  generated: new Date().toISOString(),
  sdk: "@paddleocr/paddleocr-js",
  sdkLicense: "Apache-2.0",
  models: models.map(([name]) => ({ name, license: "Apache-2.0 (PaddleOCR)" })),
};
await writeFile(path.join(out, "manifest.json"), JSON.stringify(manifest, null, 2) + "\n");
console.log("browser OCR vendor bundle written to", out);
