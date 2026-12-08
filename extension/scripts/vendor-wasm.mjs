/* Build the optional Transformers.js/WASM bundle.
 *
 * This is not part of the default build: onnxruntime-web is large and most
 * users use the server or WebLLM. Run once, after installing the package:
 *
 *   cd extension
 *   npm install --no-save @huggingface/transformers
 *   node scripts/vendor-wasm.mjs
 *   npm run build
 */
import { existsSync } from "node:fs";
import { cp, mkdir, readdir } from "node:fs/promises";
import path from "node:path";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import { build } from "esbuild";

const root = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const require = createRequire(import.meta.url);
const out = path.join(root, "vendor", "wasm");
await mkdir(out, { recursive: true });

let bundled = false;
try {
  await build({
    entryPoints: [path.join(root, "lib", "wasm-entry.js")],
    bundle: true,
    format: "iife",
    platform: "browser",
    target: ["chrome120", "firefox128"],
    outfile: path.join(out, "transformers.js"),
    minify: true,
    legalComments: "none",
    logLevel: "warning",
  });
  bundled = true;
} catch (error) {
  console.warn("esbuild could not bundle Transformers.js:", error.message);
}

if (!bundled) {
  try {
    const pkg = path.dirname(require.resolve("@huggingface/transformers/package.json"));
    const candidate = path.join(pkg, "dist", "transformers.min.js");
    if (existsSync(candidate)) {
      await cp(candidate, path.join(out, "transformers.js"));
      console.warn("Copied the prebuilt transformers.min.js instead.");
      bundled = true;
    }
  } catch (_) {
    /* reported below */
  }
}
if (!bundled) {
  console.error(
    "Install the optional dependency first:\n" +
      "  npm install --no-save @huggingface/transformers\n" +
      "then run this script again."
  );
  process.exit(1);
}

try {
  const ort = path.dirname(require.resolve("onnxruntime-web/package.json"));
  const dist = path.join(ort, "dist");
  for (const name of await readdir(dist)) {
    if (name.endsWith(".wasm") || name.endsWith(".mjs")) {
      await cp(path.join(dist, name), path.join(out, name));
    }
  }
} catch (error) {
  console.warn("Could not copy onnxruntime-web binaries:", error.message);
}
console.log("WASM bundle written to", out);
