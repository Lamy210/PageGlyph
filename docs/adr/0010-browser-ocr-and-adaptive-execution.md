# ADR 0010 — Browser OCR and adaptive execution

- Status: Accepted (PoC)
- Date: 2026-12-08

## Context

OCR currently runs only on the Python server. Users want image translation that
works in the browser, reduces upload and server CPU, and can use WASM or WebGPU
when available. The browser must still fall back to the server for quality,
compatibility or memory reasons.

## Options

| Option | Browser OCR | WebGPU | Effort | Licence |
|---|---|---|---|---|
| PaddleOCR.js (`@paddleocr/paddleocr-js`) | official PP-OCR pipeline | ONNX Runtime Web | low | Apache-2.0 |
| Custom ONNX Runtime Web pipeline | reuse existing ONNX | yes | high (DB/CTC/postprocess) | clean |
| Tesseract.js | document OCR | no | low | Apache-2.0 |
| Server RapidOCR only | no | no | none | Apache-2.0 |

PaddleOCR.js is the official browser SDK, already wraps ONNX Runtime Web and
OpenCV.js, supports WASM/WebGPU and custom model tars, and is Apache-2.0. It is
the best first PoC. A custom ONNX pipeline remains an option if the SDK's
abstraction blocks optimisation.

## Decision

- Add `/web/lab` as a PoC: load an image, run PaddleOCR.js in the browser,
  compare against `/api/v1/diagnostics/image`, translate the recognized text and
  render it back onto a canvas.
- Serve the SDK, ONNX Runtime Web binaries and PP-OCRv6 small model tars
  **locally** from an optional vendor build. No model weights are committed.
- Detect WASM, SIMD, threads, WebGPU, `shader-f16` and cross-origin isolation.
  `chooseBackend()` prefers WebGPU up to 8 MP, then WASM, then the server.
- Keep the main web UI image path on the server for now; the lab is the
  validation step before sharing the OCR/render core.
- The browser sends only recognized text to the server for translation; the
  image stays in the browser.

## Evidence

Measured on an M4/24 GB with `fixtures/manga-ja.png` (900×1300):

| Backend | Total | CER vs reference |
|---|---:|---:|
| Server RapidOCR | 949 ms | 21.9 % |
| Browser WASM SIMD | 3,445 ms | 13.1 % |
| Browser WebGPU | 5,785 ms | 13.1 % |

WASM SIMD beat WebGPU on this small page; WebGPU paid setup costs. Accuracy was
comparable. Details: `docs/benchmarks/2026-12-08-browser-ocr.md`.

## Consequences

- The browser avoids image upload and server OCR CPU; only text is sent.
- Browser OCR is slower than native on this fixture and needs a ~84 MB vendor
  bundle (SDK + ORT + OpenCV + 29 MB models).
- WebGPU is not automatically faster; the router is a policy, not a guarantee.
- WASM threads require COOP/COEP and are disabled here.
- Firefox/Safari capability and performance still need separate testing.
- Rendering is minimal (flat fill + fitted text); no inpainting or bubble-aware
  typesetting yet.
- Next: share the core with `/web`, batch inference, model unload, larger-page
  and endurance benchmarks, and evaluate WebNN/Rust kernels only if measured.
