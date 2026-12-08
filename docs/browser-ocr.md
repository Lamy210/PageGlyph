# Browser OCR (PaddleOCR.js + ONNX Runtime Web)

`/web/lab` is a working PoC that runs PaddleOCR in the browser and compares it
with the Python server. It is the first step toward fully browser-side image
translation.

## What runs where

| Step | Browser | Server |
|---|---|---|
| Image decode / crop | ✅ Canvas / ImageBitmap | — |
| Text detection | ✅ PaddleOCR.js (WASM/WebGPU) | ✅ RapidOCR |
| Text recognition | ✅ PaddleOCR.js | ✅ RapidOCR |
| Translation | optional WebLLM | ✅ Ollama/MLX |
| Text removal / render | ✅ Canvas (PoC) | ✅ OpenCV/Pillow |
| Model files | local tars (29 MB) | local ONNX |

Only recognized text leaves the browser for server translation; the image does
not need to be uploaded. The lab renders translated text back onto a canvas.

## Build the optional vendor bundle

The SDK, ONNX Runtime Web, OpenCV.js and the PP-OCRv6 small models are **not
committed**. Build them once:

```bash
cd extension
npm install --no-save @paddleocr/paddleocr-js
node scripts/vendor-browser-ocr.mjs
```

Output: `server/src/pageglyph/web/lab/vendor/` (gitignored, ~84 MB):
`paddleocr.js`, `ort/*.wasm|mjs`, `models/*.tar`, `manifest.json`.

Then open `http://127.0.0.1:51042/web/lab`.

## Adaptive execution

The lab detects and displays:

- WASM, WASM SIMD, WASM threads (`SharedArrayBuffer` + cross-origin isolation)
- WebGPU adapter and `shader-f16`
- JS heap API availability

`chooseBackend()` prefers WebGPU for images up to 8 MP, otherwise WASM, and
falls back to the server when neither is available. The measured PoC showed
WASM SIMD beating WebGPU on a 900×1300 page; the router is a starting policy,
not a universal rule.

## Model and library licences

| Component | Licence |
|---|---|
| `@paddleocr/paddleocr-js` | Apache-2.0 |
| ONNX Runtime Web | MIT |
| OpenCV.js (`@techstark/opencv-js`) | Apache-2.0 |
| PP-OCRv6 small det/rec models | Apache-2.0 (PaddleOCR) |

The models are downloaded once by the vendor script and served locally. No
weights are committed to the repository.

## Results

See `docs/benchmarks/2026-12-08-browser-ocr.md`. Summary:

- Server RapidOCR: 949 ms, CER 21.9 %.
- Browser WASM SIMD: 3,445 ms, CER 13.1 %, model load 942 ms.
- Browser WebGPU: 5,785 ms, CER 13.1 %, +30.9 MB heap.
- Browser↔server agreement: 11.4 % CER.

WASM won on this small image; WebGPU needs larger workloads or batched
inference to amortize setup. Accuracy was comparable on the synthetic fixture.

## Privacy

- The image stays in the browser.
- Only OCR text is sent to the local server for translation (or translated by
  WebLLM in the browser).
- No telemetry and no external model host at runtime: the vendor bundle serves
  models locally.

## Limitations and next steps

- The lab is a PoC; the main web UI image path still uses the server pipeline.
- WASM threads need COOP/COEP and compatibility testing.
- WebGPU detection and performance vary by browser/GPU; Safari/Firefox need
  separate testing.
- Rendering is minimal (flat fill + fitted text); no LaMa/inpainting or
  bubble-aware typesetting yet.
- Next: share the OCR/render core with `/web` so images can be translated fully
  in the browser, add batched inference and model unload, and benchmark larger
  pages and 30-minute sessions.
