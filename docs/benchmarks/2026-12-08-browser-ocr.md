# Browser OCR vs server OCR — 2026-12-08

First PoC measurement of PaddleOCR.js in the browser against the existing
Python RapidOCR path, on the same image and model family.

## Environment

- Apple M4, 24 GB, macOS.
- Playwright Chromium (Chrome for Testing 1255), headless for WASM and headful
  with `--enable-unsafe-webgpu` for WebGPU.
- `@paddleocr/paddleocr-js` 0.4.2 (Apache-2.0), PP-OCRv6 **small** det/rec,
  served locally from the repository (same family as the server's RapidOCR
  PP-OCRv6 small).
- Fixture: `fixtures/manga-ja.png`, 900×1300, synthetic (no third-party page
  content).
- Reference: `fixtures/ocr-eval.jsonl` ground truth.

Detected capabilities:

| Capability | Headless | Headful + WebGPU flag |
|---|---|---|
| WASM | yes | yes |
| WASM SIMD | yes | yes |
| WASM threads | no (not cross-origin isolated) | no |
| WebGPU | no adapter | yes |
| shader-f16 | — | yes |

## Results

| Backend | det | rec | total | model load | boxes | CER vs ref | Heap delta |
|---|---:|---:|---:|---:|---:|---:|---:|
| Server RapidOCR | — | — | **949 ms** | — | 13 | 21.9 % | — |
| Browser WASM SIMD | 1,489 ms | 1,950 ms | **3,445 ms** | 942 ms | 14 | **13.1 %** | 0.0 MB |
| Browser WebGPU | 3,961 ms | 1,746 ms | **5,785 ms** | 1,042 ms | 14 | **13.1 %** | +30.9 MB |

Browser↔server agreement (CER between the two OCR outputs): **11.4 %**.
The headful server run measured 1,447 ms; server timing varied with system load.

## Interpretation

- **WASM SIMD was faster than WebGPU on this small page.** WebGPU paid a large
  detection setup/shader cost (3.9 s vs 1.5 s) while recognition was slightly
  faster. WebGPU is not automatically better for small OCR tensors; measure per
  workload.
- Browser OCR removed the image upload and the server's OCR CPU cost. Only the
  recognized text needs to be sent to the server for translation.
- Accuracy was comparable; the browser output was slightly closer to the
  synthetic reference on this one image (13.1 % vs 21.9 % CER). A single fixture
  is not statistically meaningful.
- Model load was ~1 s from local model tars (29 MB) after the first browser
  cache fill. The vendor bundle (SDK + ORT + OpenCV + models) is ~84 MB and is
  not committed.
- Threads were unavailable because the page is not cross-origin isolated;
  enabling COOP/COEP could improve WASM further but needs compatibility tests.

## Reproduce

```bash
# 1. Build the optional vendor bundle (once)
cd extension
npm install --no-save @paddleocr/paddleocr-js
node scripts/vendor-browser-ocr.mjs

# 2. Run a server with the lab enabled
cd ..
PAGEGLYPH_WEB__ALLOW_PRIVATE_FETCH=true \
PAGEGLYPH_OCR__PROVIDER=rapidocr \
PAGEGLYPH_TRANSLATE__PROVIDER=ollama \
pageglyph serve --port 51044

# 3. Run the lab E2E (headless WASM)
cd extension
PAGEGLYPH_URL=http://127.0.0.1:51044 node tests/browser-ocr-lab-e2e.mjs

# WebGPU (headful)
PAGEGLYPH_HEADFUL=1 PAGEGLYPH_URL=http://127.0.0.1:51044 \
  node tests/browser-ocr-lab-e2e.mjs
```

Open `http://127.0.0.1:51044/web/lab` to use the lab interactively.

## Limitations

- One synthetic fixture; no claim about manga/webtoon accuracy in general.
- The server and browser use the same PP-OCRv6 small model family but different
  runtimes/post-processing, so small output differences are expected.
- No 30-minute endurance, GPU device-loss, or multi-image batch measurements
  yet.
- Browser OCR is a lab PoC; the main web UI image path still uses the server.
