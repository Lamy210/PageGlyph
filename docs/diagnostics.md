# Inspecting status, accuracy and performance

PageGlyph is local-first, so all diagnostics stay on the machine. There are
three layers: live status, per-image inspection, and repeatable evaluation.

## 1. Live status

```bash
open http://127.0.0.1:51042/status
```

The dashboard shows:

- **active stage**: `cache → ocr → group → translate → render → done`
- **what is being translated**: image size, source/target language, OCR line
  count, group count, source preview and translated preview
- per-page timing: active elapsed seconds, PDF page `x/y`, and recent
  `pages` / `per page`
- recent requests with success/failure, elapsed time and stage timings
- aggregate page stats: pages, average, p50 and max seconds per page
  (persisted in SQLite; Clear cache resets them)
- cache entries/hits, OCR engine, translation engine and model
- uptime and request counters

Machine-readable equivalents:

```bash
curl http://127.0.0.1:51042/api/v1/health
curl http://127.0.0.1:51042/api/v1/status
curl http://127.0.0.1:51042/metrics
```

`/api/v1/status` also returns `pageStats` and each active item's `meta`
(`width`, `height`, `sourceLang`, `targetLang`, `page`, `pages`, `ocrLines`,
`groups`, `preview`, `targets`). Active text previews are capped and kept in
memory only; they are never written to stdout logs.

`/metrics` is Prometheus text. It includes request counts, latency summaries
and, after image requests, `pageglyph_ocr_duration_seconds`,
`pageglyph_translate_duration_seconds` and `pageglyph_render_duration_seconds`.

## 2. Per-image diagnostics

The workbench has a **Diagnostics** tab: choose an image, set languages, tick
"Annotated image", and press "Run diagnostics". It shows OCR lines/confidence,
group source/target, stage timings and the annotated image.

For scripts, use the native endpoint to see exactly what OCR read, how it was grouped, what
was translated, and where the time went.

```bash
curl -X POST http://127.0.0.1:51042/api/v1/diagnostics/image \
  -F image=@page.png \
  -F sourceLang=ja \
  -F targetLang=en \
  -F annotate=true
```

Response fields:

| Field | Meaning |
|---|---|
| `ocr[]` | every OCR line: text, confidence, geometry, polygon, direction |
| `groups[]` | translation units: source, target, geometry, member lines |
| `timings` | `ocr_ms`, `translate_ms`, `render_ms` |
| `engine`, `model`, `cached` | which backend produced the result |
| `annotated` | base64 JPEG with blue OCR boxes and green group boxes |

To isolate OCR from translation:

```bash
curl -X POST http://127.0.0.1:51042/api/v1/diagnostics/image \
  -F image=@page.png -F sourceLang=ja -F translate=false
```

This is the quickest way to answer "is the problem OCR or translation?".
If `ocr[].text` is already wrong, the problem is OCR. If OCR is correct but
`groups[].target` is wrong, the problem is translation/grouping.

The same extra fields are included in normal translate responses
(`timings`, `imgMap` groups), and ImageTrans clients safely ignore them.

## 3. Repeatable OCR evaluation

`scripts/eval_ocr.py` computes character error rate (CER) on a JSONL manifest:

```bash
python scripts/eval_ocr.py --provider hybrid --out docs/benchmarks/ocr.json
```

Manifest:

```json
{"image": "fixtures/manga-ja.png", "lang": "ja", "text": "ground truth text"}
```

The current fixture baseline (`hybrid`):

| Fixture | CER |
|---|---:|
| `screenshot-mixed.png` | 1.66% |
| `manga-ja.png` | 21.9%* |
| `vertical-ja.png` | 53.3%* |

\* These two include **reading-order** differences between separate bubbles /
columns, not only character errors. For pure OCR accuracy use single-column
crops; the screenshot result is the cleanest signal. The script prints the
hypothesis and reference so ordering can be inspected.

For a production regression set, add real crops with known text (public-domain
or generated) and keep the manifest in `fixtures/`.

## 4. Translation evaluation

```bash
# JA→EN fixture
python scripts/eval_translation.py --provider ollama --model gemma4:e4b

# EN→JA fixture
python scripts/eval_translation.py --provider ollama --model gemma4:e4b \
  --dataset fixtures/eval-en-ja.jsonl \
  --out docs/benchmarks/en-ja.json
```

Reports:

- token F1 (lexical overlap; useful for English targets)
- character F1 (more useful for Japanese/Chinese targets)
- optional chrF++ if `sacrebleu` is installed
- per-segment source, prediction and reference
- segments/second

Current EN→JA baseline (10 segments, single-segment calls):

| Model | character F1 | segments/s |
|---|---:|---:|
| Hy-MT3-1.8B | 0.740 | 0.28 |
| Gemma 4 12B | 0.735 | 0.22 |
| Gemma 4 E4B | 0.721 | 0.94 |

The differences are small on this small set; the references favour one wording,
and single-segment throughput is not the same as batched page throughput.
Token F1 splits Japanese poorly; use character F1 for CJK targets.

## 5. A/B model comparison

```bash
python scripts/compare_models.py   --image page.png   --models gemma4:e4b,gemma4:12b   --source en --target ja   --out /tmp/model-compare.json
```

The output is grouped per model with stage timings and source/target boxes. Use
`--no-cache` for a clean comparison. OCR is reused across models when caching is
enabled, so the comparison focuses on translation.

`translate.page_context = true` (default) adds a generic instruction to keep
names, ranks, honorifics and tone consistent. It is not a glossary; it does not
add user-maintained terms. On a small single-page sample the instruction had
little visible effect, while moving E4B → 12B improved fantasy ranks and register
at roughly 2–3× the latency. Measure on your own pages before choosing a model.

## 6. Performance evaluation

```bash
python scripts/benchmark.py --images fixtures --repeat 3 \
  --provider ollama --model gemma4:e4b \
  --out docs/benchmarks/page.json
```

Records p50/p95, pages/minute, Python RSS, cache state and per-page stage
timings. For a cold run add `--no-cache`.

Measured M4 24 GB:

| Model | Manga page | JA→EN token F1 |
|---|---:|---:|
| Hy-MT3-1.8B | 4.46 s | 0.877 |
| Gemma 4 E4B | ~9 s | — |
| Gemma 4 12B | 21.3 s | 0.899 |

Long webtoon (690×8785, English→Japanese, Vision tiled + E4B): ~25 s.

## 7. Improvement loop

1. Pick 10–30 representative pages (manga, screenshot, webtoon, PDF).
2. Record `diagnostics/image` JSON for each before a change.
3. Run `eval_ocr.py` and `eval_translation.py`.
4. Change one variable: model, OCR provider, tile size, prompt, glossary.
5. Re-run and compare CER/F1, stage timings and memory.
6. Keep the change only if accuracy improves without unacceptable latency.
7. Add the hard cases to `fixtures/` so they become regression tests.

## 8. Where to improve next

| Area | Lever | Expected effect |
|---|---|---|
| OCR | PP-OCRv6 medium, CoreML EP | accuracy / speed |
| OCR | hybrid Vision (Latin) + Rapid (CJK) | English accuracy, 3–5× faster OCR |
| OCR | line-level crops for very small text | fewer B/E errors |
| Grouping | bubble detection / line merge | better context, fewer mixed boxes |
| Translation | Gemma 4 12B / Hy-MT3-7B | better nuance, ~2–5× slower |
| Translation | glossary + page context | terminology consistency |
| Translation | OCR correction pass | fixes residual OCR noise before MT |
| Typesetting | LaMa inpainting / bubble masks | cleaner art |
| Performance | render cache, batching, Vision | already significant |
| Performance | parallel batch / PDF jobs | throughput |

## Privacy

Active previews and recent history are held in memory only. They are not
written to access logs. Set `server.status_preview = false` before screen
sharing to omit source/target previews from status responses. The normal
OCR/translation/render cache and page timing statistics are a local SQLite store;
the cache may contain source/translated text. Disable caching or Clear cache to
remove those entries. A public instance protects `/api/v1/status` with the API
token.

Diagnostics are served by the local server only. The API does not write source
text to logs, and `annotate=true` is generated in memory. Do not expose
`/api/v1/diagnostics` on a public instance without an API token.
