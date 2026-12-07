# Local model comparison — Apple M4, 24 GB (2026-12-08)

This note compares the current default (Hy-MT3-1.8B) with Google's Gemma 4
family on the same machine. All models run locally through Ollama; no cloud API
is involved.

## Machine / setup

| | |
|---|---|
| Chip | Apple M4, 24 GB unified memory |
| OS | macOS 26.5.2 |
| Runtime | Ollama 0.40.21 (Metal) |
| OCR | RapidOCR / PP-OCRv6 small |
| Fixtures | `fixtures/manga-ja.png`, `fixtures/vertical-ja.png`, `fixtures/screenshot-mixed.png` |

## Measured

| Model | Licence | Size | Manga page (7 bubbles) | JA→EN token F1* | Single-segment speed |
|---|---|---:|---:|---:|---:|
| **Hy-MT3-1.8B Q4_K_M** | Apache-2.0 | 1.3 GB | **4.46 s** | 0.877 | 2.38 seg/s |
| **Gemma 4 12B Q4** | Apache-2.0 | 7.7 GB | **21.3 s** | **0.899** | 0.30 seg/s |
| **Gemma 4 E4B Q4** | Apache-2.0 | 9.5 GB | **9.1 s** | — | ~0.94 seg/s (EN→JA fixture) |
| Gemma 4 26B-A4B Q4 | Apache-2.0 | ~16 GB | not run (needs 18–20 GB GPU limit) | — | — |
| Gemma 4 31B | Apache-2.0 | ~19 GB | not viable on 24 GB | — | — |

\* Token F1 is a lexical overlap metric on the 20-segment JA→EN fixture. It
rewards copying reference wording; use it for regression tracking, not as a
human-quality verdict.

Gemma 4 12B example outputs (EN→JA, thinking disabled):

```text
Please confirm your shipping address before placing the order.
→ ご注文の前に配送先住所を確認してください。

This software is provided as-is, without warranty of any kind.
→ このソフトウェアは現状のまま提供され、いかなる種類の保証もありません。

She said she would call you back after the meeting.
→ 彼女は会議の後に折り返し電話をすると言っていました。
```

These are more idiomatic than the 1.8B model in a few places, but the difference
is a matter of nuance, not basic adequacy.

## Independent COMET reference (FLORES-200, 1,012 sentences)

From the public 20-model comparison (November 2026), for context:

| Model | EN→JA COMET | JA→EN COMET | Licence |
|---|---:|---:|---|
| Gemma 4 26B | 92.45 | 88.70 | Apache-2.0 |
| Gemma 4 12B | 92.36 | 88.50 | Apache-2.0 |
| Hunyuan-MT 7B | 92.42 | 87.98 | Tencent community |
| TranslateGemma 12B | 91.88 | 87.98 | Gemma Terms |
| Qwen3.5 9B | 91.64 | 88.04 | Apache-2.0 |
| TranslateGemma 4B | 91.27 | 87.29 | Gemma Terms |
| MADLAD-400 3B | 89.24 | 87.61 | Apache-2.0 |

Gemma 4 12B is unusually strong for a general-purpose Apache-2.0 model and
beats TranslateGemma 12B on this benchmark. The current Hy-MT3-1.8B is much
faster but is not in that table; the local F1 result above is the relevant
regression measure.

## Important: disable Gemma 4 thinking

Gemma 4 enables a reasoning channel by default. With a small token budget the
visible `content` can be empty because the budget is consumed by reasoning.
PageGlyph sets this automatically for Gemma 4:

```json
{"reasoning_effort": "none"}
```

If you call Ollama directly, include that field. With it disabled, the 12B
model produced the outputs above and the page benchmark completed in 21.3 s.

## Practical recommendation

| Use case | Model |
|---|---|
| Daily/fast translation | **Hy-MT3-1.8B** |
| Quality-first local, can wait ~20 s/page | **Gemma 4 12B** |
| Balance of speed and quality | **Gemma 4 E4B** or **Hy-MT3-7B** |
| Best local quality, willing to tune GPU memory | Gemma 4 26B-A4B |
| Translation-specific but licence-sensitive | TranslateGemma 12B (opt-in) |

Gemma 4 12B fits comfortably in 24 GB (~8–12 GB peak) but is ~5× slower than
Hy-MT3-1.8B on a manga page. E4B measured 9.1 s on the same fixture and is
the better daily Gemma option; 12B is for difficult pages or quality checks.
A 690×8785 English webtoon with Vision-tiled OCR + E4B took ~25 s end to end. 26B-A4B requires raising the macOS GPU wired
limit (`sudo sysctl iogpu.wired_limit_mb=18432`) and leaves little headroom; it
is not the default.

## Reproduce

```bash
ollama pull gemma4:12b
pageglyph models list

python scripts/eval_translation.py --provider ollama --model gemma4:12b
python scripts/benchmark.py --images fixtures --repeat 2 \
  --provider ollama --model gemma4:12b --no-cache
```

Raw data: `2026-12-08-translation-quality-gemma4-12b.json`.
