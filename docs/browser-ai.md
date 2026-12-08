# Optional in-browser translation (WebLLM / WASM)

PageGlyph normally translates on the local server. The extension can instead
run a model inside the browser, which keeps source text out of the server
process and works when the server is not running. This is **opt-in and
experimental**; the server remains the default and the fallback.

## Backends

| Backend | Runtime | Default model | Notes |
|---|---|---|---|
| `server` | Local PageGlyph server | configured server model | Default, best quality |
| `webllm` | WebGPU | `Qwen2.5-1.5B-Instruct-q4f16_1-MLC` | Bundled WebLLM; needs WebGPU |
| `wasm` | WASM / WebGPU | user supplied (e.g. `Xenova/opus-mt-ja-en`) | Optional Transformers.js bundle |

The WebLLM bundle (5.9 MB minified) is built into the extension and loaded only
when a browser backend is selected. Its tokenizer runs as WebAssembly. The
Transformers.js/WASM bundle is larger and is generated on demand (below).

## Enabling WebLLM

1. Open the extension options.
2. Under **Browser translation**, choose **In-browser WebLLM (WebGPU)**.
3. Keep or change the model id, then tick **Allow downloading the model
   weights**.
4. Click **Load model** and grant the model-host permission.
5. Save. Translation now uses the browser; if loading or inference fails it
   falls back to the local server automatically.

Model files are downloaded from the model host on first use and cached by the
browser. Nothing is uploaded: only model files are fetched. No telemetry is
sent.

## Enabling the WASM backend

The default build does not include Transformers.js because
`onnxruntime-web` is large. Build it once:

```bash
cd extension
npm install --no-save @huggingface/transformers
node scripts/vendor-wasm.mjs
npm run build
```

Then choose **In-browser WASM (Transformers.js)** and set a translation model
id. The adapter loads the model with `device: "wasm"` (WebGPU is used when the
runtime supports it) and reads ONNX WASM binaries from `vendor/wasm/`.

Recommended model: `Xenova/opus-mt-ja-en` (Helsinki-NLP Opus-MT). Check the
model card before use: Opus-MT weights are commonly CC-BY-4.0, which requires
attribution. Do not use a model whose licence you have not verified.

## Model and library licences

| Component | Licence |
|---|---|
| `@mlc-ai/web-llm` | Apache-2.0 |
| `@mlc-ai/web-tokenizers` (WASM) | Apache-2.0 |
| `Qwen2.5-1.5B-Instruct` | Apache-2.0 |
| `@huggingface/transformers` | Apache-2.0 |
| `onnxruntime-web` | MIT |
| User-selected translation model | check the model card |

PageGlyph never bundles model weights. Every model is downloaded by the user's
browser after explicit consent.

## Why an offscreen document

MV3 service workers can be terminated and do not reliably expose WebGPU. The
extension creates an **offscreen document** (Chrome) with the `WORKERS` reason
and runs inference there. Firefox has no offscreen API in this extension; a
browser backend there reports an error and falls back to the server.

## Limitations

- WebLLM needs WebGPU; Safari/Firefox support varies.
- The first load downloads hundreds of MB and can take minutes.
- Quality and speed are below the server's Gemma 4 E4B path; treat this as a
  privacy/offline fallback, not the best-quality option.
- The offscreen document may be closed by the browser under memory pressure;
  the next request reloads the model.
- The WASM path is adapter-tested with mocks and requires the vendor build; it
  is not exercised in CI because the model download is large.
- CI cannot run WebGPU, so only the routing, parsing and server-fallback paths
  are tested automatically. The Playwright test verifies that a browser backend
  without consent falls back to the server.

## Privacy

- Default (`server`): no model download and no external request.
- Browser backend: only model files are fetched, after consent. Source text
  stays in the browser and is not sent to the model host.
- If inference fails, the text is sent to the local PageGlyph server instead
  (the normal local path).
