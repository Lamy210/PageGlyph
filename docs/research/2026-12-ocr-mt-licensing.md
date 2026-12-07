# OCR, MT, Inpainting, PDF & Typesetting for PageGlyph (Dec 2026)

Scope: local-first, Apache-2.0, Apple Silicon 24 GB, JA/ZH/KO/EN priority, image + Canvas + PDF input.
All licenses verified from model cards / LICENSE files / repo metadata in Dec 2026. "Weight license" is what
matters for redistribution; repo license alone is not enough.

**License tiers used below**

| Tier | Meaning | Usable in an Apache-2.0 product? |
|---|---|---|
| **A** | OSI permissive (Apache-2.0 / MIT / BSD / OFL) | Yes, bundle or auto-download, keep NOTICE |
| **B** | Source-available with use restrictions (OpenRAIL-M, Gemma Terms, Llama Community, Tencent Hunyuan) | Code can stay Apache-2.0; weights are **not** Apache and cannot be relicensed; redistribution must carry the upstream terms. Some are gated. |
| **C** | Non-commercial or strong copyleft (CC-BY-NC*, AGPL, GPL) | No (redistribution/derivative risk) |

---

## 0. Bottom line

| Layer | Primary pick | License | Fallback |
|---|---|---|---|
| Text-line OCR (fast path) | **PP-OCRv6 medium/small via RapidOCR + onnxruntime CoreML EP** | A (Apache-2.0) | PP-OCRv5 server rec; Apple Vision |
| Layout / tables / complex pages | **PaddleOCR-VL-1.8 (0.9B, MLX 4-bit or GGUF)** | A (Apache-2.0) | DeepSeek-OCR-2 (Apache-2.0, 3.4B); dots.ocr (MIT) |
| Vertical Japanese | PP-OCRv6 + column rotation; **manga-ocr** for bubbles; **Tesseract jpn_vert** fallback | A | NDLOCR (CC-BY-4.0, attribution) |
| Translation JA↔EN/ZH/KO | **Hy-MT3-7B (or 1.8B) 4-bit** | A (Apache-2.0) | TranslateGemma-12B (B, Gemma Terms, gated); Qwen3.8-27B (A) |
| Text removal | **OpenCV Telea/NS for flat backgrounds; LaMa ONNX for photos** | A | MI-GAN (MIT); AOT-GAN (Apache) |
| PDF render/extract | **pypdfium2 (PDFium) + pdfplumber** | A (Apache + BSD-3 / MIT) | macOS PDFKit/CoreGraphics |
| Typesetting | **Pillow + libraqm + HarfBuzz + Noto CJK / IPAex** | A | CoreText (native vertical forms) |

Rule of thumb for a 24 GB Mac: keep a **34M-param OCR** and a **4-bit 7B MT** resident (~5 GB total), and
load a **0.9B–3.4B page VLM** or **LaMa** only on demand.

---

## 1. OCR

| Engine | Code lic. | Weight lic. | Size | Languages (JA / ZH / KO) | Vertical JA | Apple Silicon path | Speed / RAM (est. unless stated) | Gated |
|---|---|---|---|---|---|---|---|---|
| **PP-OCRv6** (PaddleOCR) | Apache-2.0 | Apache-2.0 (repo) | tiny 1.5M / small / medium 34.5M | 50 langs single model: zh-Hans/Hant, en, **ja**, 46 Latin; KO needs v5 Korean rec | Trained for vertical; JA tategaki needs validation | RapidOCR → ONNX + **CoreML EP** (ANE/GPU); Paddle CPU also works | ~0.1–0.5 s/page CPU; <0.5 GB | No |
| **PP-OCRv5** | Apache-2.0 | Apache-2.0 | mobile ~16 MB rec; server ~80 MB | Single rec model: zh, zh-Hant, en, **ja**; KO separate | Yes: vertical-text rec score **0.9314** (JA rec 0.7372) | RapidOCR/Paddle ONNX | ~0.2–0.8 s/page | No |
| **PaddleOCR-VL-1.8** | Apache-2.0 | Apache-2.0 | 0.9B (bf16 ~1.8 GB) | ~109 langs family claim; 17-lang MDPBench 91.02 | Layout-aware, handles columns; verify tategaki order | **official GGUF** + **mlx-community 4/5/6/8-bit** | 4.34 pages/s on A100; est. 1–3 s/page 4-bit on M-series; ~1–2 GB | No |
| **RapidOCR** | Apache-2.0 | Apache-2.0 (converted Paddle models) | 1.5M–80M | via `lang_type` (`japan`, `korean`, …) | inherits PP-OCR | onnxruntime **CoreML**, MNN, OpenVINO | fastest CPU/ANE path | No |
| **Apple Vision** | OS framework (proprietary, free to call) | n/a (no weights shipped) | 0 | en, fr, de, es, it, pt, **ja**, **ko**, **zh-Hans/Hant**, yue, ru, uk, th, vi, ar (query `supportedRecognitionLanguages()`) | **Unreliable**; standard request often returns nothing on tategaki | native, zero download | ~0.1–0.3 s/page, near-zero RAM | n/a |
| **Tesseract 5.5.5** | Apache-2.0 | Apache-2.0 (`tessdata_best`) | ~2–15 MB/lang | 100+; `jpn` + **`jpn_vert`** | Dedicated `jpn_vert`: **81.6%** char acc vs `jpn` 2.2% on vertical scans (3rd-party) | brew/libtesseract; CPU only | ~1–5 s/page; low RAM | No |
| **manga-ocr** | Apache-2.0 | Apache-2.0 | ~110M (ViT+decoder, ~400 MB) | Japanese only | **Best-in-class** for vertical bubbles (~98.7% column acc, 3rd-party) | PyTorch MPS / ONNX | ~0.3–1 s/crop | No |
| **Surya 2.5** | Apache-2.0 | **AI Pubs Open RAIL-M (modified)** | 689M | 15 listed: en, zh, ja, ko, ar, fr, de, … | VLM layout+OCR; JA supported | `mlx_vlm.server`, llama.cpp, vLLM | 4.5 pages/s H100; est. 1–2 s/page M-series | No |
| **DeepSeek-OCR-2** | weights Apache-2.0 (no repo-root LICENSE found — verify code) | **Apache-2.0** | 3.4B | multilingual (card), strong docs/tables | grounding boxes; JA quality unverified | **mlx-community bf16/4/6/8-bit**, GGUF | est. 2–5 s/page 4-bit; ~2.5 GB | No |
| **dots.ocr** | MIT | **MIT** | 3B (1.7B LLM) | multilingual; zh/en strongest | layout model; JA moderate | mlx-community 4/8-bit, GGUF | SOTA OmniDocBench text/tables/order; est. 2–5 s/page | No |
| **olmOCR-2-7B** | Apache-2.0 | Apache-2.0 | 7B | **English only** | n/a | vLLM/llama.cpp/MLX | high accuracy EN PDF→MD; ~5–15 GB | No |
| **Florence-2** | MIT | MIT | 0.23B/0.77B | English-centric; weak CJK | no | transformers/MPS | fast, but OCR quality dated | No |
| **HunyuanOCR-1.5** | Tencent license | **Tencent Hunyuan Community** | 1.1B | multilingual, strong | yes | llama.cpp/vLLM | good, but license excludes **EU/UK/KR** | No |
| **MinerU2.5** | Apache-2.0 + thresholds / some AGPL | mixed | 1.2B | zh/en | partial | vLLM/GGUF | avoid mixed licensing | No |

**OCR findings**

1. **PP-OCRv6 is the best fit for the fast path.** 34.5M params, single model for 50 languages incl. Japanese,
   +5.1% recognition / +4.6% detection Hmean over PP-OCRv5_server at **2.37× GPU speed**, and it still beats
   Qwen3-VL-235B / GPT-5.5 on the authors' in-house set. Via RapidOCR it runs under onnxruntime's **CoreML EP**
   (`use_coreml: true`, `MLComputeUnits: ALL`), i.e. GPU/ANE with no Python ML framework.
   Docs: https://github.com/PaddlePaddle/PaddleOCR/blob/main/docs/version3.x/algorithm/PP-OCRv6/PP-OCRv6.en.md
2. **PP-OCRv5 remains the safe, well-documented baseline**, with an explicit vertical-text metric (0.9314) and
   Japanese in the default rec model (0.7372). Docs: https://github.com/PaddlePaddle/PaddleOCR/blob/main/docs/version3.x/algorithm/PP-OCRv5/PP-OCRv5.md
3. **Apple Vision cannot be the only Japanese engine.** It is free, instant, and excellent for horizontal EN/JA/ZH/KO,
   but multiple 2026 reports show the standard text request returning nothing for tategaki, and VisionKit collapsing
   vertical boxes into a thin horizontal band. Use it for speed/language detection, not for vertical JA.
   https://unpixel.tech/blog/ocr-chinese-japanese-korean · https://developer.apple.com/forums/thread/772972
4. **Vertical Japanese needs a dedicated path.** Tesseract's `jpn_vert` is the cheapest credible fallback
   (81.6% vs 2.2%), and `manga-ocr` is dramatically better on speech bubbles. PP-OCRv6/5 can read vertical lines but
   reading order must be reconstructed column-by-column (right→left) from detection boxes.
   https://brasspage.com/tesseract-japanese · https://github.com/kha-white/manga-ocr
5. **For complex layouts/tables use a VLM, not a line recognizer.** PaddleOCR-VL-1.8 leads OmniDocBench v1.6 (97.44)
   and Real5 (94.67) at 0.9B, with official GGUF and MLX 4-bit builds — the best accuracy-per-byte on a 24 GB Mac.
   https://huggingface.co/PaddlePaddle/PaddleOCR-VL-1.8 · https://huggingface.co/mlx-community/PaddleOCR-VL-1.8-4bit
6. **dots.ocr (MIT) and DeepSeek-OCR-2 (Apache-2.0) are the permissive VLM alternates**; dots.ocr has the cleanest
   license chain (MIT, Qwen2.5-VL base), DeepSeek-OCR-2 is newer and smaller than olmOCR but its Apple path depends
   on community MLX/GGUF ports. olmOCR-2 is excellent but **English-only**. Surya 2.5 is strong and small but its
   weights are **OpenRAIL-M**, not Apache — usable, but it adds use restrictions and notice obligations.
7. **Avoid** HunyuanOCR (Tencent license excludes EU/UK/South Korea), MinerU (Apache + MAU/revenue thresholds, and
   some releases AGPL-3.0), and Florence-2 for CJK.

**OCR ranking for PageGlyph:** ① PP-OCRv6 via RapidOCR/CoreML ② PaddleOCR-VL-1.8 (complex pages) ③ PP-OCRv5
④ Apple Vision (horizontal speed path) ⑤ Tesseract `jpn_vert` + manga-ocr (vertical JA) ⑥ DeepSeek-OCR-2 / dots.ocr
(VLM alternates) ⑦ Surya 2.5 (only if OpenRAIL is acceptable).

---

## 2. Machine translation

| Model | Weight license | Params | Languages | JA↔EN reputation | Quantization / MLX | OpenAI-compatible serving | Gated |
|---|---|---|---|---|---|---|---|
| **Hy-MT3-7B / 1.8B / 30B-A3B** (Tencent, Nov 2026) | **Apache-2.0**, explicitly "no additional restrictions" | 1.8B / 7B / 30B (3B active) | **102** | New SOTA family; 43% fewer mistranslations, 74% fewer omissions vs Hy-MT2; **explicitly tuned for OCR-error tolerance and image translation** | official **GGUF**; `hunyuan_v1_dense` supported by mlx-lm (MLX conversion works) | llama.cpp / Ollama / vLLM / mlx_lm.server | No |
| **Hy-MT2-7B / 1.8B / 30B-A3B** (2026) | **Apache-2.0** | 1.8B / 7B / 30B | 38 | Strong, superseded by Hy-MT3 | official GGUF | same | No |
| **Hunyuan-MT-7B / Chimera-7B** (2025) | **Tencent Hunyuan Community** (not EU/UK/KR) | 7B | 33 | WMT25 1st in 30/31 categories | GGUF/MLX exist | yes | No |
| **TranslateGemma 4B/12B/27B** (Jan 2026) | **Gemma Terms** (B) | 4B / 12B / 27B | 55 evaluated | Best quality-per-size; 12B ≈ Gemma 3 27B; strong WMT25 human eval; keeps text-in-image ability | **mlx-community 4/8-bit**, GGUF, vLLM build | yes (needs custom lang-code template) | **Yes (manual)** |
| **Qwen3.8-27B / Qwen3-8B / Qwen3-4B** | **Apache-2.0** | 4B–27B | 100+ | General LLM; good but not MT-tuned; prompt-heavy | mlx-community 4/8-bit | yes | No |
| **Gemma 4 12B / 26B-A4B / 31B** (Jul 2026) | **Apache-2.0** | 12B–31B | 140+ (family) | General multimodal; multilingual but not MT-specialized | mlx-community, GGUF | yes | No |
| **Qwen3-MT** | **API only — no weights** | n/a | 92 | Commercial API, fine-tuned from Qwen3 | n/a | Alibaba API only | n/a |
| **MADLAD-400 3B/7B/10B** | Apache-2.0 | 3B–10B | 400+ | 2023-era; broad coverage, lower adequacy | GGUF/MLX | yes | No |
| **NLLB-200** | **CC-BY-NC-4.0** (C) | 600M / 1.3B / 3.3B | 202 | 2022-era; poor vs modern LLMs | yes | yes | No |
| **Opus-MT** | Apache-2.0 | ~75M | ~1000 pairs | Fast, low quality; useful offline fallback | ONNX/CPU | via CTranslate2 wrappers | No |
| **Tower-Plus 9B / 2B** | **CC-BY-NC-SA-4.0** (C) | 2B / 9B | 27, European-centric | Good European; not JA-focused | GGUF exists | yes | No |
| **SakuraLLM 14B/7B** | **CC-BY-NC-SA-4.0** (C) | 1.5B–32B | JA→ZH | Excellent JA→ZH for novels/galge, **not JA→EN** | GGUF/MLX | yes | No |
| **LLaMA 3.2/3.3/4** | Llama Community (B) | 1B–405B | 8–12 | Weaker than dedicated MT at same size; 70B too big for 24 GB | GGUF/MLX | yes | Yes |

**Translation findings**

1. **Hy-MT3 is the decisive 2026 change.** It is **Apache-2.0 with no extra clauses** (verified in
   `LICENSE.txt`), covers 102 languages, and the paper explicitly targets *image translation* and tolerance to OCR
   noise — exactly PageGlyph's use case. The 7B at 4-bit (~4.5 GB) is the best quality/size/license trade-off;
   the 1.8B (~1.2 GB) is a good "always resident" tier. https://huggingface.co/tencent/Hy-MT3-7B ·
   https://arxiv.org/abs/2611.27673
2. **Do not use Hunyuan-MT-7B for a global product.** Its LICENSE excludes the **EU, UK and South Korea** and is a
   Tencent community license, even though the repo has no `license:` tag. Hy-MT2/3 replace it with Apache-2.0.
   https://huggingface.co/tencent/Hunyuan-MT-7B/blob/main/License.txt
3. **TranslateGemma is the quality leader but a licensing downgrade.** 4B/12B/27B, 55 languages, 12B beats Gemma 3
   27B, and it retains image-text translation. But it is under **Gemma Terms** and **gated** on HF — unusable for a
   zero-friction first-run download in an Apache-2.0 app without asking the user for an HF token and accepting
   Google's terms. Ship it only as an optional, user-authorized backend.
   https://blog.google/innovation-and-ai/technology/developers-tools/translategemma · https://arxiv.org/abs/2601.09012
4. **Qwen3-MT has no open weights.** "Qwen-MT"/Qwen3-MT is an Alibaba Model Studio API (92 languages). Only the base
   Qwen3/Qwen3.8 weights are Apache-2.0; prompting them is not the same as the MT-tuned model.
   https://docs.qwencloud.com/developer-guides/text-generation/qwen-mt
5. **Gemma 4 is Apache-2.0** (a major 2026 license change) and non-gated, so 12B/26B-A4B/31B are viable general
   fallbacks for languages Hy-MT3 handles poorly — but they are generalists, not MT models.
   https://huggingface.co/google/gemma-4-31B-it
6. **Disqualify for commercial redistribution:** NLLB-200 (CC-BY-NC), Tower-Plus (CC-BY-NC-SA), SakuraLLM
   (CC-BY-NC-SA, and JA→ZH only). MADLAD-400 (Apache) and Opus-MT (Apache) are license-clean long-tail fallbacks.
7. **Prompt/format practicalities.** Hy-MT3 uses an explicit source/target language tag and a chat template; its
   official GGUF means `llama-server` / Ollama work today. TranslateGemma needs a structured
   `source_lang_code`/`target_lang_code` payload; use the Infomaniak vLLM-compatible template or replicate it.
   https://huggingface.co/Infomaniak-AI/vllm-translategemma-4b-it

**MT ranking for PageGlyph:** ① Hy-MT3-7B (Apache, best fit) ② Hy-MT3-1.8B (resident/low-RAM) ③ TranslateGemma-12B
(best quality, but Gemma Terms + gated) ④ Qwen3.8-27B / Gemma 4 (Apache generalists) ⑤ MADLAD-400 / Opus-MT
(long-tail/offline fallback). Disqualified: NLLB, Tower-Plus, SakuraLLM, Hunyuan-MT (license), Qwen3-MT (no weights).

---

## 3. Text removal / inpainting

| Option | License | Size / speed | Best for | Notes |
|---|---|---|---|---|
| **OpenCV Telea / Navier-Stokes** | Apache-2.0 | instant, 0 MB | flat backgrounds, UI, speech bubbles | `cv2.inpaint`; quality collapses on texture |
| **LaMa** (big-lama, ONNX) | **Apache-2.0** (repo + weights via releases) | 51M, ~0.5 GB, 0.2–1 s/crop M-series | photos, scans, large text blocks | best quality/cost; run via onnxruntime; no need for IOPaint |
| **MI-GAN** | **MIT** (code and `LICENSE-WEIGHTS`) | ~4M, very fast | real-time preview, low RAM | 512px Places2 model; slightly weaker on large holes |
| **AOT-GAN** | Apache-2.0 | ~15M | textured backgrounds | older; good Apache fallback |
| **SD 1.5 inpainting** | **CreativeML OpenRAIL-M** (B) | ~2 GB fp16, 5–20 s/crop | tricky textured/graphic regions | use restrictions; slow on 24 GB Mac |
| **SDXL inpainting** | **OpenRAIL++** (B) | ~6 GB, 20–60 s/crop | high-res photos | overkill for text boxes |
| **FLUX.1 Fill [dev]** | **Non-commercial** (C) | large | — | exclude |

**Inpainting recommendation:** two-stage — OpenCV Telea when the mask is on a near-uniform background (measurable by
local variance), LaMa ONNX otherwise; MI-GAN for live preview. **Do not depend on IOPaint**: the repo is
**archived (last push Apr 2025)** and Apache-2.0, so it is forkable but unmaintained; wiring LaMa/MI-GAN directly is
simpler and avoids its web UI/dependency surface. https://github.com/Sanster/IOPaint ·
https://github.com/advimman/lama · https://github.com/Picsart-AI-Research/MI-GAN/blob/main/LICENSE-WEIGHTS

Caveat: LaMa/AOT-GAN were trained on Places2/COCO; the released checkpoints are distributed under the repo's
permissive license, but if PageGlyph ever *fine-tunes*, re-check dataset terms.

---

## 4. PDF

| Library | License | Rendering | Text extraction | Verdict |
|---|---|---|---|---|
| **pypdfium2** (PDFium) | **Apache-2.0 + BSD-3-Clause** | fast, accurate, GPU-free | yes (chars + boxes) | **Primary choice** |
| **PyMuPDF (fitz)** | **AGPL-3.0** (or paid) | fastest | best | **Avoid** — AGPL infects the combined work |
| **pdfplumber** | **MIT** (pdfminer.six MIT) | no | excellent tables/words | use alongside pypdfium2 |
| **OCRmyPDF** | **MPL-2.0** (but requires **Ghostscript AGPL-3.0** + Tesseract) | via pypdfium2 | adds OCR text layer | **Optional external CLI only**; do not bundle — Ghostscript is AGPL |
| **Poppler** (`pdftoppm`) | **GPL-2.0** | good | good | **Avoid** — GPL binary distribution |
| **pdf.js** | Apache-2.0 | WASM/JS | yes | good for Canvas/web view |
| **qpdf / pikepdf** | Apache-2.0 / MPL-2.0 | — | — | safe for PDF rewriting/encryption |
| **macOS PDFKit / CoreGraphics** | OS framework | native, excellent | yes | zero-dependency option for rendering/thumbnails |

**PDF recommendation:** render with **pypdfium2** at 200–300 DPI (A4 @ 200 DPI ≈ 12 MB RGB), extract words/tables
with **pdfplumber** when a text layer exists; only OCR pages whose text layer is missing/garbled. Treat OCRmyPDF as
a user-installed optional tool, never a bundled dependency: it is MPL-2.0 itself but **requires Ghostscript
(AGPL-3.0)** and Tesseract. Avoid PyMuPDF (AGPL) and Poppler (GPL) entirely — all of these would force copyleft
obligations on an Apache-2.0 distribution.
https://github.com/pypdfium2-team/pypdfium2/tree/main/LICENSES · https://github.com/jsvine/pdfplumber ·
https://github.com/ocrmypdf/OCRmyPDF · https://gitlab.freedesktop.org/poppler/poppler/-/blob/master/COPYING

For **Canvas** (HTML/WebGL) input, capture pixels via WebKit/`WKWebView` snapshots rather than reimplementing layout;
no extra license surface.

---

## 5. Typesetting

| Component | License | Role | Notes |
|---|---|---|---|
| **Pillow** | **MIT-CMU** | raster compositing, text drawing | `ImageDraw.text(..., direction="ttb")` needs **libraqm ≥ 0.7**; it delegates to Raqm and does **not** expose OpenType `vert`/`vrt2` |
| **libraqm** | MIT | complex-script layout for Pillow | horizontal + TTB paragraph direction |
| **HarfBuzz** | MIT ("Old MIT") | shaping, `vert`/`vrt2`/`kern`, vertical advances | use `uharfbuzz` for production vertical CJK |
| **FriBidi** | LGPL-2.1 | RTL (Arabic/Hebrew) | dynamic link is fine |
| **Noto Sans/Serif CJK JP** | **SIL OFL-1.1** | JA/ZH/KO glyphs + vertical forms | has `vmtx`/`vhea` and `vert` glyphs; subset with fonttools |
| **IPAex Gothic/Mincho** | **IPA Font License v1.0** | Japanese | commercial use, embedding and redistribution allowed; derivatives must be renamed and kept under IPAFL |
| **Source Han Sans/Serif** | **SIL OFL-1.1** | CJK | same design family as Noto |
| **fonttools** | MIT | subsetting, metric extraction, embedding | needed to keep output PDFs small |
| **BudouX** | Apache-2.0 | Japanese phrase/line breaking | helps avoid bad kinsoku breaks |
| **ICU** | Unicode-3.0 | line breaking, locale data | permissive |
| **CoreText** | OS framework | **native vertical typesetting** (`kCTVerticalFormsAttributeName`) | best quality on macOS; call via PyObjC |

**Typesetting findings**

- **Horizontal text is a solved problem**: Pillow + libraqm + HarfBuzz + Noto/IPAex handles JA/ZH/KO/EN, RTL and
  font fallback. Use `anchor="lt"`/`"mm"` and measure with `font.getbbox`.
- **Vertical CJK is not solved by Pillow alone.** `direction="ttb"` gives top-to-bottom advances, but:
  punctuation substitution (、。→ vertical forms), long-vowel orientation (ー), small kana positioning, ruby
  (furigana) and kinsoku line breaking all need explicit handling. Two viable paths:
  1. **HarfBuzz TTB** (`hb_direction=TTB`, features `vert,vrt2`) + `hb_font_get_glyph_v_advance`, drawing glyphs
     individually into Pillow — cross-platform, fully Apache/MIT.
  2. **CoreText** vertical frames on macOS — best rendering, but macOS-only and requires a PyObjC bridge.
  https://pillow.readthedocs.io/en/stable/reference/ImageDraw.html
- **Fit-to-box**: JA→EN usually needs 1.3–1.8× the character count (width growth depends on the font); EN→JA shrinks
  width sharply but needs taller lines. Implement binary-search font size + line breaking, with a minimum-size floor
  and ellipsis/overflow policy.
- **Output**: raster overlay (Pillow) is simplest and always license-clean. If the deliverable must stay a PDF with
  selectable text, embed subset fonts via **fonttools** and write text with **reportlab (BSD-3)** or CoreGraphics;
  PDF vertical writing mode (WMode 1) is poorly supported by reportlab, so vertical pages are usually better
  rasterized or drawn glyph-by-glyph.
- **Font licensing is not a blocker**: OFL and IPAFL both allow embedding in documents/images and commercial
  redistribution; keep the license text in the app's third-party notices and do not sell the fonts standalone.

---

## 6. OpenAI-compatible serving on Apple Silicon

| Server | License | OpenAI API | Apple Silicon | Translation-only models | Notes |
|---|---|---|---|---|---|
| **mlx_lm.server** | MIT | `/v1/completions`, `/v1/chat/completions`, `/v1/models` | native MLX | Yes (any causal LM; Hy-MT3 `hunyuan_v1_dense` and Gemma 3/4 supported) | **Best embedded/default choice**; ~4.5 GB for 7B-4bit |
| **mlx-vlm.server** | MIT | OpenAI-style chat + images | native MLX | OCR VLMs (PaddleOCR-VL, dots.ocr, DeepSeek-OCR-2) | continuous batching, prefix cache; use for page VLM |
| **Ollama** | MIT | `/v1/chat/completions`, `/v1/responses` | Metal | Yes, via GGUF + Modelfile; **not** in the official library for Hy-MT3/TranslateGemma | easy UX; can bundle or detect a user install |
| **llama.cpp `llama-server`** | MIT | OpenAI-compatible | Metal | Yes (official Hy-MT3 GGUF, PaddleOCR-VL GGUF) | smallest dependency for GGUF |
| **vLLM + vllm-metal** | Apache-2.0 (plugin) | full OpenAI server | **yes since v0.28 (Sep 2026)** | Yes | concurrent serving; heavier; good for batch/desktop "pro" mode |
| **LM Studio** | **Proprietary** (free for personal/internal business, no redistribution) | yes | MLX + GGUF | Yes | **optional user-provided backend only**; cannot be bundled |

**Serving recommendation:** ship an in-process **MLX** path (`mlx_lm` for MT, `mlx-vlm` for page VLMs) and expose an
optional **OpenAI-compatible localhost endpoint** so power users can point PageGlyph at Ollama/LM Studio/vLLM.
Translation-only models are just chat models with a template, so all four servers work — the only special cases are
TranslateGemma's language-code payload and Hy-MT3's language tags.
https://github.com/ml-explore/mlx-lm/blob/main/mlx_lm/server.py · https://docs.ollama.com/api/openai-compatibility ·
https://github.com/vllm-project/vllm-metal · https://lmstudio.ai/app-terms

---

## 7. Recommended 24 GB pipeline

```
PDF/Canvas/image
  └─ pypdfium2 render (200–300 DPI) ──► page bitmap
       ├─ has good text layer? → pdfplumber words+boxes
       └─ else → PP-OCRv6 (RapidOCR/CoreML) line boxes+text
                 └─ complex layout/table? → PaddleOCR-VL-1.8 4-bit (MLX)
                 └─ vertical JA? → column detection + PP-OCRv6; manga-ocr / Tesseract jpn_vert fallback
  └─ group into paragraphs/columns ──► Hy-MT3-7B 4-bit (MLX) with context + glossary
  └─ fit text ──► OpenCV Telea (flat bg) or LaMa ONNX (photo)
  └─ typeset ──► Pillow+HarfBuzz (horizontal) / HarfBuzz-TTB or CoreText (vertical)
  └─ export raster overlay or PDF (fonttools + reportlab/CoreGraphics)
```

| Resident set | RAM (4-bit/est.) |
|---|---|
| PP-OCRv6 medium + RapidOCR/ORT | 0.3–0.8 GB |
| Hy-MT3-7B 4-bit + KV cache | 4.5–6 GB |
| LaMa ONNX (on demand) | 0.5–1 GB |
| PaddleOCR-VL-1.8 4-bit (on demand, unload MT if needed) | 1.5–2.5 GB |
| OS + app + page buffers | 3–5 GB |
| **Typical peak** | **8–11 GB** (27B MT or 7B OCR VLM would push 18–22 GB — possible but not co-resident) |

---

## 8. License compliance checklist

1. **Keep the code Apache-2.0**, but ship a `THIRD_PARTY_NOTICES` that distinguishes code, weights and fonts.
2. **Never relicense weights.** Apache-2.0 weights (PaddleOCR, Hy-MT3, Qwen3, Gemma 4, DeepSeek-OCR-2, dots.ocr,
   LaMa, MI-GAN) can be redistributed with NOTICE; Gemma Terms/Tencent/OpenRAIL weights cannot be described as
   Apache-2.0 and must carry their own terms.
3. **Avoid gated weights in the default path.** TranslateGemma and LLaMA require HF auth/terms acceptance; keep them
   as opt-in downloads. Hy-MT3, PaddleOCR-VL, PP-OCRv6, Qwen3, Gemma 4 are non-gated.
4. **Do not link AGPL/GPL.** That excludes PyMuPDF (AGPL), Poppler (GPL), Ghostscript (AGPL, pulled in by OCRmyPDF)
   and any GPL OCR plugin. OCRmyPDF may be suggested to users as an external install, but not bundled.
5. **OpenRAIL obligations.** If Surya/Chandra weights are used, propagate the use restrictions to downstream users
   and do not claim OSI status for those weights.
6. **Font notices.** Include OFL-1.1 and IPAFL-1.0 texts; do not sell fonts standalone; rename any modified IPA font.
7. **Dataset caveat.** LaMa/AOT-GAN checkpoints are permissively licensed, but fine-tuning on Places2/COCO or
   scanned material may import dataset terms — get legal review before shipping a fine-tune.

---

## 9. Verification gaps (benchmark before committing)

- **Vertical Japanese end-to-end**: PP-OCRv6 vs PP-OCRv5 vs Tesseract `jpn_vert` vs manga-ocr on 200 real tategaki
  pages, measuring char accuracy **and** column reading order (the usual failure mode).
- **PaddleOCR-VL-1.8 MLX 4-bit** on M-series: pages/s, peak RAM, and whether its reading order is reliable for
  right-to-left vertical columns.
- **Hy-MT3-7B 4-bit JA↔EN** on document-style text with OCR noise (the paper claims robustness; verify on your data),
  plus glossary/term-locking behaviour.
- **TranslateGemma-12B** only if you accept Gemma Terms; compare against Hy-MT3-7B on JA→EN and EN→JA.
- **Typesetting**: HarfBuzz-TTB vs CoreText for 、。ー、small kana, ruby, and kinsoku; measure line-break quality.
- **License metadata hygiene**: PP-OCRv6 HF repos currently omit a `license:` field (repo is Apache-2.0), and the
  PaddleOCR-VL-1.8 card contains an unresolved license TODO comment — pin exact revisions and archive the LICENSE
  files you rely on.

---

### Primary sources

OCR: https://github.com/PaddlePaddle/PaddleOCR · https://huggingface.co/PaddlePaddle/PaddleOCR-VL-1.8 ·
https://github.com/RapidAI/RapidOCR · https://github.com/tesseract-ocr/tesseract/releases/tag/5.5.5 ·
https://github.com/tesseract-ocr/tessdata_best · https://developer.apple.com/documentation/vision/vnrecognizetextrequest ·
https://github.com/kha-white/manga-ocr · https://huggingface.co/datalab-to/surya-ocr-2.5 ·
https://huggingface.co/rednote-hilab/dots.ocr · https://huggingface.co/allenai/olmOCR-2-7B-1025 ·
https://huggingface.co/deepseek-ai/DeepSeek-OCR-2 · https://huggingface.co/microsoft/Florence-2-large ·
https://huggingface.co/tencent/HunyuanOCR

MT: https://huggingface.co/tencent/Hy-MT3-7B · https://arxiv.org/abs/2611.27673 ·
https://huggingface.co/tencent/Hy-MT2-7B · https://huggingface.co/tencent/Hunyuan-MT-7B ·
https://blog.google/innovation-and-ai/technology/developers-tools/translategemma · https://arxiv.org/abs/2601.09012 ·
https://huggingface.co/google/gemma-4-31B-it · https://huggingface.co/Qwen/Qwen3.8-27B ·
https://docs.qwencloud.com/developer-guides/text-generation/qwen-mt · https://huggingface.co/Unbabel/Tower-Plus-9B ·
https://huggingface.co/facebook/nllb-200-distilled-600M · https://huggingface.co/google/madlad400-3b-mt ·
https://huggingface.co/Helsinki-NLP/opus-mt-ja-en · https://huggingface.co/SakuraLLM/Sakura-14B-Qwen3-v2.0beta1-GGUF

Inpainting/PDF: https://github.com/advimman/lama · https://github.com/Picsart-AI-Research/MI-GAN ·
https://github.com/researchmm/AOT-GAN-for-Inpainting · https://huggingface.co/runwayml/stable-diffusion-inpainting ·
https://github.com/pypdfium2-team/pypdfium2 · https://github.com/pymupdf/PyMuPDF · https://github.com/jsvine/pdfplumber ·
https://github.com/ocrmypdf/OCRmyPDF

Typesetting/serving: https://pillow.readthedocs.io/en/stable/reference/ImageDraw.html · https://github.com/HOST-Oman/libraqm ·
https://github.com/harfbuzz/harfbuzz · https://github.com/notofonts/noto-cjk · https://moji.or.jp/ipafont/license/ ·
https://github.com/google/budoux · https://github.com/ml-explore/mlx-lm · https://github.com/Blaizzy/mlx-vlm ·
https://github.com/vllm-project/vllm-metal · https://docs.ollama.com/api/openai-compatibility · https://lmstudio.ai/app-terms
