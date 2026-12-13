# PageGlyph

**Local-first translation for images, manga, web pages, canvas, SVG and scanned PDFs.**

PageGlyph runs OCR, translation, text removal and typesetting entirely on your
machine. It exposes an **ImageTrans-compatible API** (so the official ImageTrans
browser extension works unmodified), an **OpenAI-compatible API**, and a
friendly workbench UI.

- No cloud account, API key or per-page fee required.
- Apache-2.0 code; model weights are chosen for licence compatibility.
- Apple Silicon optimized (MLX), but runs on Linux and x86 too.
- Nothing leaves your machine unless you explicitly configure an external model.

> PageGlyph is an independent project. It is not affiliated with or endorsed by
> ImageTrans/BasicCAT; compatibility is implemented from the public API contract.

## Status

| Milestone | State |
|---|---|
| P0 — ImageTrans-compatible local server | **Implemented** |
| P1 — Model quality, benchmarks, render cache, batch/PDF | **First measurements recorded** |
| P2 — Chrome/Firefox page extension (text/images/canvas/SVG/PDF) | **Working preview** (MV3, Chrome + Firefox build) |

See [`openspec/`](openspec/) for requirements and [`docs/adr/`](docs/adr/) for
architecture decisions.

## Quick start

Requirements: Python 3.11–3.13, macOS 13+ or Linux, ~6 GB disk for OCR + a
small translation model.

```bash
git clone https://github.com/Lamy210/PageGlyph.git
cd PageGlyph
python -m venv .venv && source .venv/bin/activate
pip install -e ".[mlx,macos]"        # or ".[dev]" for development
pageglyph serve
```

Open <http://127.0.0.1:51042> for the workbench. First image translation loads
the OCR models; the first MLX translation downloads a ~2 GB 4-bit model.

### With Ollama (recommended for best quality)

```bash
ollama pull hf.co/tencent/Hy-MT3-1.8B-GGUF:Q4_K_M   # Apache-2.0, or:
ollama pull qwen3:4b
pageglyph serve
```

PageGlyph detects Ollama on `127.0.0.1:11434` automatically. Force a provider
with `PAGEGLYPH_TRANSLATE__PROVIDER=ollama` and a model with
`PAGEGLYPH_TRANSLATE__MODEL=...`.

### CLI

```bash
pageglyph translate manga/page-01.jpg -s ja -t en -o out --json
pageglyph ocr screenshot.png -s ja
pageglyph pdf scan.pdf -s ja -t en -o scan-en.pdf
pageglyph doctor
pageglyph models list
pageglyph models install hymt3-1.8b   # Ollama, Apache-2.0
pageglyph models install qwen3-4b --backend mlx
```

`models list` shows licence, size, installed state and a suggested
`translate.model`. Restricted models are opt-in and clearly flagged.

## ImageTrans compatibility

In the official ImageTrans extension/Android settings, set the server URL to:

```
http://127.0.0.1:51042
```

Supported out of the box:

| Endpoint | Purpose |
|---|---|
| `POST /translate` | Whole image → translated image + `imgMap.boxes` |
| `POST /translateRegion` | Crop → source text + engine results |
| `GET /list`, `GET /version` | Instance discovery |
| `GET /settings`, `/translator`, `/scantranslator`, `/index` | Compatibility pages |
| CORS + `Access-Control-Allow-Private-Network` | Chrome/Firefox localhost access |
| `WS /imagetrans` | Desktop client relay (`set_name_and_password`, `Translate`/`TranslateRegion`, `keep_alive`) |

`withoutImage=true`, `type=html`, JSONP `callback`, `displayName`, `password`,
`apis` (per-request OpenAI-compatible host/key/model), `template` and
`saveToFile` are accepted. See
[`docs/research/2026-12-imagetrans-compat.md`](docs/research/2026-12-imagetrans-compat.md)
for the full contract.

### OpenAI-compatible clients

Point any OpenAI client at `http://127.0.0.1:51042/v1` (no key needed on
loopback):

- `GET /v1/models`
- `POST /v1/chat/completions` (streaming and non-streaming)
- `POST /v1/translate` — `{texts, sourceLang, targetLang}`
- `POST /v1/ocr` — multipart image or JSON data URI

## How it works

```
image ──▶ decode/EXIF ──▶ OCR (PP-OCRv6 / Vision)
                            │
                            ▼
                    line grouping (bubbles, vertical JA)
                            │
                            ▼
              batched JSON translation (MLX / Ollama / OpenAI)
                            │
                            ▼
        text removal (flat fill + OpenCV inpaint) ──▶ typesetting (Pillow)
                            │
                            ▼
                 JPEG/PNG/WebP + imgMap boxes
```

- **OCR:** RapidOCR + PP-OCRv6 by default (Apache-2.0, JA/ZH/KO/EN, vertical
  columns). Apple Vision and Tesseract are optional. Long webtoon strips are
  split into overlapping native-resolution tiles so OCR does not downscale
  comic lettering; English pages use the Vision fast path via `hybrid`.
- **Translation:** MLX in-process (Apple Silicon), Ollama, LM Studio, llama.cpp,
  vLLM or any OpenAI-compatible server.
- **Model guidance:** Hy-MT3-1.8B is the fast default (Apache-2.0);
  Hy-MT3-7B is the quality upgrade. Gemma 4 12B (Apache-2.0) gives stronger
  nuance at ~20 s/page, and Gemma 4 E4B is the faster Gemma option. Qwen3 is
  the automatic MLX fallback. Restricted licences (TranslateGemma, NLLB,
  SakuraLLM, old Hunyuan-MT) are never downloaded by default.
  See `docs/benchmarks/2026-12-08-gemma4-local.md`.
- **PDF:** PDFium via `pypdfium2` (no AGPL PyMuPDF, no GPL Poppler).
  Synchronous translation plus durable background jobs with status, progress,
  cancellation and result download (`/api/v1/translate/pdf/jobs`).
- **Cache:** SQLite (WAL) for OCR and translations.

## Browser-like web UI

Start the server and open `http://127.0.0.1:51042/web`. Paste a URL and press
**Translate**: the page is proxied into the shell, translated in place, and can
be switched back to the original. It needs no extension and handles
`X-Frame-Options`/CSP that block ordinary iframes.

- Toolbar: URL, back/forward/reload, target-language quick switch,
  Translate/Original/Cancel, settings.
- Generic text pages: source language detection, visible-first translation,
  English→Japanese and other language pairs.
- Select text to translate just that passage in a popup without touching the
  rest of the page.
- Text, images, CSS backgrounds, canvas and SVG; dynamic content; link routing.
- Optional in-browser WebLLM (WebGPU) translation.
- Sandboxed iframe, SSRF guard, private fetch off by default.

See [`docs/web-ui.md`](docs/web-ui.md). `GET /web/proxy` is HTML-only and blocks
private addresses unless `web.allow_private_fetch` is enabled.

### Manga readers

The web UI is a generic reverse proxy and does not ship site-specific reader
adapters. Sites that block framing or server-side proxying may require the
browser extension, or a future domain-agnostic headless-browser mode.

### Browser OCR lab (PoC)

`/web/lab` runs PaddleOCR.js in the browser (WASM SIMD or WebGPU) with locally
served PP-OCRv6 models, compares it with the server OCR, and renders translated
text onto a canvas. Build the optional vendor bundle once:

```bash
cd extension
npm install --no-save @paddleocr/paddleocr-js
node scripts/vendor-browser-ocr.mjs
```

Measured on `fixtures/manga-ja.png` (900×1300): server 949 ms / 21.9% CER,
browser WASM 3,445 ms / 13.1% CER, browser WebGPU 5,785 ms / 13.1% CER. WASM
beat WebGPU on this small image. See [`docs/browser-ocr.md`](docs/browser-ocr.md)
and [`docs/benchmarks/2026-12-08-browser-ocr.md`](docs/benchmarks/2026-12-08-browser-ocr.md).

## Browser extension (P2)

The extension lives in [`extension/`](extension/). Features:

- Whole-page text translation with bilingual/overlay modes and exact revert.
- Viewport-first ordering (600 px prefetch band) and optional scroll-only
  translation for very long pages.
- `<img>`, `<picture>`, CSS background images, `<canvas>` and SVG `<text>`.
- Per-site controls, auto-translate list, local pairing token.
- Bundled pdf.js viewer for scanned PDFs.
- Optional in-browser translation with WebLLM (WebGPU) or Transformers.js
  (WASM); see [`docs/browser-ai.md`](docs/browser-ai.md).

Build and development instructions are in
[`extension/README.md`](extension/README.md).

## Configuration

Config precedence: CLI flags → environment → `config.toml` → defaults.

Default locations:

- macOS: `~/Library/Application Support/PageGlyph/config.toml`
- Linux: `~/.local/share/pageglyph/config.toml`

Environment variables use `PAGEGLYPH_` and `__` for nesting:

```bash
PAGEGLYPH_TRANSLATE__PROVIDER=ollama
PAGEGLYPH_TRANSLATE__MODEL=hf.co/tencent/Hy-MT3-1.8B-GGUF:Q4_K_M
PAGEGLYPH_TRANSLATE__TARGET_LANG=en
PAGEGLYPH_OCR__PROVIDER=rapidocr
PAGEGLYPH_SERVER__PORT=51042
```

Example `config.toml`:

```toml
[translate]
provider = "auto"          # auto | mlx | ollama | openai | none
model = ""                 # empty = auto-detect / default
allow_external = false     # required for non-local hosts
batch_size = 16
page_context = true       # inject a page-level consistency instruction

[ocr]
provider = "auto"          # auto | rapidocr | vision | hybrid | tesseract
languages = ["ja", "en"]
line_reocr = true          # extra pass for Latin lines in long strips
# use_coreml = true        # opt-in; needs rapidocr>=3.7 and macOS CoreML EP

[image]
output_format = "jpeg"
text_removal = "inpaint"
mask_dilation_ratio = 0.12  # mask grows with glyph height; 0 disables

[cache]
enabled = true
# max_image_entries = 2000   # 0 = unlimited; oldest entries are evicted
# max_ocr_entries = 50000

[web]
enabled = true
allow_private_fetch = false  # SSRF guard; enable only for local test pages
```

`ocr.use_coreml` is off by default: in the public PoC, 2 of 3 cases were slower
than the CPU provider while the recognised text matched. Measure it on your
own machine before enabling it. The option requires `rapidocr>=3.7` (the
version that exposes the CoreML engine flag) and macOS `onnxruntime` with the
CoreML execution provider; otherwise RapidOCR falls back to CPU.

Translation rows are capped by `translate.cache_max_entries` (default
200,000; 0 disables the cap) and the oldest entries are evicted first.

Print the effective config with secrets redacted:

```bash
pageglyph config
```

## Privacy and security

- Server binds to `127.0.0.1` by default.
- No telemetry, analytics or auto-update calls.
- External model hosts require explicit opt-in (`allow_external = true`).
- Optional browser models download weights only after explicit consent; source
  text stays in the browser. Without consent nothing is downloaded.
- API keys are never logged; `/api/v1/config` redacts them.
- Request logs contain metadata only, not document text or images.
- `server.public = true` requires an API token for every request, including
  loopback connections through a reverse proxy. Administration endpoints also
  reject untrusted `Host` headers and cross-origin browser requests.

See [`SECURITY.md`](SECURITY.md) for reporting vulnerabilities.

## Development

```bash
uv venv --python 3.12 && source .venv/bin/activate
uv pip install -e ".[dev,macos]"
pytest -q
ruff check . && ruff format --check .
pageglyph doctor
```

Performance and quality harness:

```bash
python scripts/make_fixtures.py
python scripts/benchmark.py --images fixtures/ --repeat 3 --provider ollama
python scripts/eval_translation.py --provider ollama
python scripts/compare_models.py --image page.png --models gemma4:e4b,gemma4:12b
python scripts/quality_gate.py
```

Every benchmark report records the full condition (git SHA, model digest, OCR
identity, image digests, cache mode and stage timings); see
[`docs/benchmarks/README.md`](docs/benchmarks/README.md).

Measured on an Apple M4 / 24 GB with Hy-MT3-1.8B Q4_K_M: **3.6 s p50 cold** (4.5 s for a 7-bubble manga page; OCR + translation +
typesetting), **~5 ms warm** from cache, **0.877 token F1**
on the 20-segment JA→EN fixture. See
[`docs/benchmarks/2026-12-08-apple-m4-24gb.md`](docs/benchmarks/2026-12-08-apple-m4-24gb.md).

Extension smoke test (real Chromium, local server):

```bash
cd extension
npm install && npm run build
npm run test:e2e      # CHROME_PATH=/path/to/chrome if needed
```

It translates page text, images, canvas and SVG, then reverts to the original.

## Licence

Apache-2.0. See [`LICENSE`](LICENSE) and [`NOTICE`](NOTICE). Model weights and
optional external tools keep their own licences; see
[`docs/research/2026-12-ocr-mt-licensing.md`](docs/research/2026-12-ocr-mt-licensing.md).
