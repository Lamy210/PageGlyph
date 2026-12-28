# Competitor Benchmark Framework — Torii, Koharu, BallonsTranslator (2026-12-26)

This document fulfils the P2 task "Benchmark against Torii, Koharu,
BallonsTranslator" from `openspec/changes/manga-translation-pipeline/tasks.md`.

Actual execution of competitor tools on real hardware was not possible in this
CI-constrained environment (no network access to clone/install their
dependencies, no GPU provisioning for their ML models). Following PageGlyph's
convention for tasks requiring external tooling, this deliverable is a
**structured benchmark framework plus manual-verification checklist** that
defines exactly what to measure, how to measure it, and where to record results
when someone runs these tools on a suitable machine.

## Scope and constraints

- **No performance claims.** This document defines methodology, not results.
  Any future measurements must follow the condition-record rules in
  `docs/benchmarks/README.md`.
- **License boundaries respected.** BallonsTranslator is GPL-3.0 — its
  algorithms may be studied but no code, comments, or identifiers may be copied
  into PageGlyph (Apache-2.0). Koharu is MIT OR Apache-2.0 and is code-compatible.
  Torii's license must be verified before any code-level adoption.
  See `docs/research/2026-12-08-oss-integration.md` for the full audit.
- **Same input, same conditions.** All comparisons must use identical fixture
  images, the same source/target language pair, and equivalent model tiers.
  Cross-machine or cross-model p50/p95 comparisons are prohibited by convention.

## Tools under comparison

| Tool | Repository | License | Pipeline model |
|---|---|---|---|
| **PageGlyph** | Lamy210/PageGlyph | Apache-2.0 | Server (Python) + browser extension; bubble detection → OCR → grouping → translation → inpaint → typeset |
| **Koharu** | koharu-rs/koharu | MIT OR Apache-2.0 | Rust CLI; panel → text → bubble → onomatopoeia detection with separated inference models |
| **BallonsTranslator** | dmMaze/BallonsTranslator | GPL-3.0 | Python GUI; modular detection → recognition → mask → translation → typesetting pipeline |
| **Torii** | (verify current repo) | (verify) | Manga translation pipeline; context management, typesetting |

### PageGlyph baseline (existing records)

These are the reference numbers that competitor measurements should be compared
against. Do not re-measure PageGlyph unless running on the exact same machine.

| Record | Source | Key figures |
|---|---|---|
| Quality baseline | `docs/benchmarks/2026-12-10-quality-baseline.md` | E2E p50 7,878 ms, p95 9,055 ms (Hy-MT3, Apple M4) |
| P1 baseline | `docs/benchmarks/2026-12-10-p1-baseline.md` | E2E p50 9,803 ms, p95 11,145 ms (6 fixtures, Hy-MT3) |
| Layout grouping | `docs/benchmarks/2026-12-08-layout-typesetting.md` | 2,000 lines: 59.7 ms (spatial index, 69× over all-pairs) |
| Glyph mask | `docs/benchmarks/2026-12-08-glyph-mask.md` | Noise 85.5%→30.5%, gradient 50.6%→34.7% mask area |
| End-to-end | `docs/research/2026-12-08-oss-integration.md` | manga-ja.png: 10.4 s total, OCR 2.7 s, MT 6.5 s, render 1.05 s, 7 groups |

All PageGlyph baselines used: Apple M4 24 GB, macOS 26.5.2, Python 3.12,
Hybrid OCR (Vision + RapidOCR PP-OCRv6 small), Hy-MT3 Q4_K_M via Ollama,
cold cache, synthetic tuning fixtures.

## Comparison dimensions

### 1. Detection quality

| Metric | Definition | How to measure |
|---|---|---|
| Bubble IoU | Intersection-over-union of detected bubble regions vs ground truth | Run each tool's detector on shared fixtures; compare bounding polygons |
| Text-line recall | Fraction of ground-truth text lines detected | Count detected lines overlapping GT by ≥50% area |
| Text-line CER | Character error rate of OCR output vs GT transcription | Levenshtein distance / GT length per line |
| Panel segmentation | Correctness of panel boundary detection | Visual inspection + boundary deviation in pixels |
| Classifier accuracy | Serifu/onoma/narration classification F1 | PageGlyph has a classifier (`manga/classifier.py`); compare if others expose one |

### 2. Translation quality

| Metric | Definition | How to measure |
|---|---|---|
| BLEU / chrF | N-gram / character n-gram overlap with reference translations | Use held-out evaluation fixtures in `fixtures/eval/` (not yet populated — see tuning/evaluation split rules in `docs/benchmarks/README.md`) |
| Glossary adherence | % of glossary terms correctly translated | Define a 20-term test glossary; count hits in output |
| Context consistency | Same character name translated identically across pages | PageGlyph tracks characters via `GlossaryStore.add_character_name`; check if competitors maintain cross-page consistency |
| Hallucination rate | Translations containing content absent from source | Manual spot-check on 50 segments |

### 3. Rendering and typesetting

| Metric | Definition | How to measure |
|---|---|---|
| Overflow rate | % of bubbles where text exceeds bounds | PageGlyph never truncates (grows box then shrinks font to 4 px floor); verify competitors' behaviour |
| Vertical text support | Correct top-to-bottom, right-to-left CJK layout | PageGlyph shifts CJK punctuation to cell center (`_VERTICAL_PUNCT_CENTER`); check competitors |
| Inpaint quality | PSNR/SSIM of restored background vs original clean region | Requires clean-reference pairs in fixtures |
| Font matching | Style/size similarity to surrounding text | Subjective 1–5 scale on 20 samples |

### 4. Performance

| Metric | Definition | How to measure |
|---|---|---|
| Stage latency (p50/p95) | Per-stage wall time: detection, OCR, translation, inpaint, render | Each tool must expose stage timing or be externally profiled |
| End-to-end throughput | Pages processed per minute | Batch-run on 20-page CBZ; total wall time |
| Peak memory (RSS) | Maximum resident set size during processing | PageGlyph uses macOS `sysctl`/`vm_stat` (no psutil); use `/usr/bin/time -l` or equivalent |
| Cold start time | Time from invocation to first result | Includes model loading |

### 5. Pipeline features

| Feature | PageGlyph | Koharu | BallonsTranslator | Torii |
|---|:---:|:---:|:---:|:---:|
| Bubble detection | ✅ YOLO ONNX + OpenCV fallback | ✅ Separated inference | ✅ Modular detectors | (verify) |
| OCR engine | Hybrid (Vision + RapidOCR) | (verify) | Multiple backends | (verify) |
| Grouping algorithm | Spatial grid bucket (69× speedup) | (verify) | MST line-merge (GPL) | (verify) |
| Translation context | Panel-level neighbor context | (verify) | Per-block | (verify) |
| Glossary / TM | SQLite glossary + TMX import/export | (verify) | (verify) | (verify) |
| Character tracking | Cross-page via `series_id` | (verify) | (verify) | (verify) |
| Inpainting | Adaptive dilation + glyph mask + OpenCV | (verify) | (verify) | (verify) |
| Typesetting safety | Grow-then-shrink, never truncates | Page-fit + grow-before-shrink | (verify) | (verify) |
| Vertical CJK | Punctuation centering, RTL reading order | (verify) | (verify) | (verify) |
| Batch processing | CBZ/ZIP/image-folder | (verify) | (verify) | (verify) |
| Side-by-side compare | Original vs translated view | (verify) | (verify) | (verify) |
| Browser extension | Chrome/Firefox (WXT) | N/A | N/A | (verify) |
| API server | FastAPI + ImageTrans-compatible | N/A | N/A | (verify) |
| License | Apache-2.0 | MIT OR Apache-2.0 | GPL-3.0 | (verify) |

Fill in `(verify)` cells when running the actual tools.

## Methodology

### Prerequisites

1. Prepare shared fixtures: use PageGlyph's `fixtures/` directory as the common
   input set. Add real manga pages (rights-cleared) to `fixtures/eval/` before
   claiming generalisation (per the tuning/evaluation split rule).
2. Install each tool at its latest tagged release (record commit SHA).
3. Configure equivalent models: if comparing translation quality, all tools
   must use the same MT backend (e.g., same Ollama model endpoint) or document
   the model difference explicitly.
4. Record the full condition block per `docs/benchmarks/README.md`: git SHA,
   platform, Python/Rust version, OCR identity, model digest, cache state,
   warmup/repeat counts, image SHA-256 digests.

### Execution

```bash
# For each tool, run:
# 1. Cold start (no cache, model unloaded)
# 2. Warm start (model loaded, cache cleared)
# 3. Cached start (second pass on same images)
# Repeat ≥3 times; report p50/p95/mean/max per stage.

# PageGlyph reference command:
python scripts/benchmark.py --images fixtures --repeat 3 --warmup 1 \
  --provider ollama --model <model> --no-cache \
  --out docs/benchmarks/<date>-<machine>-competitor.json
```

For Koharu, BallonsTranslator, and Torii, adapt their CLI/GUI to process the
same fixture directory and capture per-stage timing. If a tool does not expose
stage-level timing, use external profiling (`hyperfine`, `time -l`, or Python
`cProfile`).

### Recording results

Create `docs/benchmarks/<date>-competitor-comparison.md` following the existing
report format. Include:
- Full condition block for every tool (not just PageGlyph)
- Per-stage p50/p95 table
- Detection quality metrics (IoU, recall, CER)
- Translation quality metrics (BLEU/chrF on eval fixtures)
- Rendering observations (overflow, vertical text, inpaint)
- Failures list (any image that a tool could not process)

Do not drop failed inputs from the record.

## Manual-verification checklist

This checklist is for a human or agent running on a machine with network access
and sufficient compute to install and execute all four tools.

- [ ] **Environment setup**: Clone Torii, Koharu, BallonsTranslator at latest tagged releases. Record commit SHAs. Verify licenses.
- [ ] **Fixture preparation**: Confirm `fixtures/` images are usable. Create `fixtures/eval/` with ≥5 rights-cleared real manga pages. Generate `benchmark-manifest.json` entries for eval fixtures.
- [ ] **Model alignment**: Configure all tools to use the same translation backend (or document differences). Record model digests.
- [ ] **Detection benchmark**: Run bubble/text detection on all fixtures. Compute IoU, recall, CER. Record in comparison table.
- [ ] **Translation benchmark**: Run full pipeline on all fixtures. Compute BLEU/chrF against reference translations. Check glossary adherence (20-term test glossary). Check character-name consistency across pages.
- [ ] **Rendering benchmark**: Inspect overflow, vertical text, inpaint quality. Score font matching (1–5, 20 samples).
- [ ] **Performance benchmark**: Measure cold/warm/cached p50/p95 per stage. Measure peak RSS. Measure batch throughput (20-page CBZ).
- [ ] **Feature matrix**: Fill in the `(verify)` cells in the pipeline features table above.
- [ ] **Report**: Write `docs/benchmarks/<date>-competitor-comparison.md` with full condition blocks. Update this framework document's feature table with verified data.
- [ ] **License gate**: Confirm no GPL/AGPL code was copied into PageGlyph. Document any algorithmic insights adopted (reference only, no code transfer).

## References

- Existing competitor research: `docs/research/2026-12-14-competitor-pipeline-review.md`
- OSS integration review: `docs/research/2026-12-08-oss-integration.md`
- Benchmark conventions: `docs/benchmarks/README.md`
- PageGlyph quality baseline: `docs/benchmarks/2026-12-10-quality-baseline.md`
- PageGlyph P1 baseline: `docs/benchmarks/2026-12-10-p1-baseline.md`
- Layout/typesetting benchmarks: `docs/benchmarks/2026-12-08-layout-typesetting.md`
- OpenSpec proposal: `openspec/changes/manga-translation-pipeline/proposal.md`
