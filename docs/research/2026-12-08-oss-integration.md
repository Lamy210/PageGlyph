# OSS integration review — 2026-12-08

PageGlyph stays Apache-2.0 and local-first. This review read the actual source
of the projects below (default-branch HEAD via the GitHub API), not just their
READMEs. GPL/AGPL projects were used for **algorithm descriptions only**; no
code, comments or identifiers were copied.

## Inspected revisions

| Project | Commit SHA | Code licence | Use |
|---|---|---|---|
| koharu-rs/koharu | `3dc5dccac4011a3149583d285923939ecff5e190` | MIT OR Apache-2.0 | Techniques; code compatible |
| ogkalu2/comic-translate | `8977b91a4f7a40c3917c5a268e9e7d78e1d818da` | Apache-2.0 | Techniques; code compatible |
| dmMaze/BallonsTranslator | `e17066333cd23bf3f09e2434143befa112d89074` | **GPL-3.0** | Algorithms only |
| FluentRead/FluentRead | `c4cdcb26189b420375e50a912983deb2423a6a5c` | **GPL-3.0** | Algorithms only |
| downot/manga-translator-lite | `7298e9b44258cb4a545bf7c413c24f74855cee71` | **GPL-3.0** | Algorithms only |
| zyddnys/manga-image-translator | `89d7a8ead7fc6f9b21236a6c51d3854ccfe0acbf` | **GPL-3.0** | Algorithms only |
| kha-white/manga-ocr | `c333b5d36e88d539d6b040b4c4cf90ad5ecd4f69` | Apache-2.0 (weights declared Apache-2.0) | Optional future model |
| kha-white/mokuro | `9f79b1281066f953ec6e5d1e7086c401fa8da159` | **GPL-3.0** | Algorithms only |
| advimman/lama | `786f5936b27fb3dacd2b1ad799e4de968ea697e7` | Apache-2.0 (weights not declared by authors) | Optional future model |
| funstory-ai/BabelDOC | `e38355768e083f7daa12eb8212370ce4b92c8987` | **AGPL-3.0** | Algorithms only |

## Adopted in this cycle

| Change | Source technique | PageGlyph implementation | Measured effect |
|---|---|---|---|
| Spatial grouping | Avoid all-pairs proximity grouping (koharu/comic-translate both have faster spatial paths) | `core/grouping.py::_candidate_pairs` grid buckets; candidate superset, identical groups | 2,000 lines 4,120 ms → 59.7 ms (69×) |
| Multi-column reading order | Recursive cut / column ordering (koharu `order.rs`) | Conservative single vertical-gutter split, LTR for horizontal, RTL for vertical CJK | Two-column synthetic tests pass |
| Overflow-safe typesetting | Page-fit + grow-before-shrink ideas (koharu `placement/size.rs`) | `image/render.py` grows into uniform bubble, then shrinks to a 4 px floor, never truncates | 100×40 box: 5 lines needed/4 drawn → box 144×84, all text kept |
| Glyph mask | Otsu + connected components with background rejection (comic-translate `content.py`, koharu `layers.rs`) | `image/inpaint.py::_glyph_mask`, median-colour padding, old contrast mask as fallback | Noise 85.5% → 30.5% mask area; gradient 50.6% → 34.7% |
| Size-aware dilation | Dilation derived from glyph size (koharu/comic-translate) | `adaptive_dilation`, `image.mask_dilation_ratio` | Scales 3 px (16 px text) → 9 px (72 px text), capped |
| Bounded cache | LRU/entry-cap design (generic; FluentRead 512-entry caches) | `core/cache.py::_trim` per table; oldest rowid evicted | New eviction tests |
| SSRF-safe image fetch | Not from OSS; security requirement | `api/rest.py` `validate_image_url` + `_download_image` | Non-HTTP/private rejected; redirect/size/type caps |

## Evaluated but not adopted (yet)

| Idea | Why not now |
|---|---|
| **manga-ocr** as a second Japanese recogniser | 424 MB weights; training data is Manga109-s. Keep as an explicit opt-in download, not bundled. |
| **LaMa / MI-GAN** inpainting | LaMa weights have no author-declared licence (third-party Apache claim); MI-GAN is MIT but 28 MB and needs ONNX Runtime tiling. Offer as opt-in later. |
| **Panel-bounded inpaint windows** (koharu `windows.rs`) | Larger change; OpenCV inpaint is fast enough at current page sizes. |
| **Seam-aware webtoon virtual pages** (comic-translate `chunk.py`) | Valuable for very tall strips but needs a patch/overlay model; deferred. |
| **Full recursive XY-cut with erosion ties** (koharu `order.rs`) | Current single-gutter split is conservative; full recursion needs panel data to avoid regressions. |
| **IntersectionObserver viewport gating** (FluentRead) | Would delay off-screen translation; deferred until there is a setting and scroll/bfcache tests. |
| **Digital-vs-scan PDF gate** (BabelDOC 1 % area / 12 pt heuristic) | PDF path already separates raster pages; not urgent. |
| **MST line-merge splitting** (BallonsTranslator, GPL) | Current proximity grouping is adequate after the spatial-index fix; revisit with real over-merge reports. |

## Licence guardrails

- Do not copy from koharu's GPL dependencies, BallonsTranslator, FluentRead,
  manga-translator-lite, manga-image-translator, mokuro or BabelDOC.
- Model weights are treated separately from code. Non-permissive or
  unclear-weight models are never bundled; they may only be optional downloads
  with a visible licence notice.
- No new runtime dependency was added in this cycle.

## Reproducibility

- Grouping/typesetting numbers: `docs/benchmarks/2026-12-08-layout-typesetting.md`.
- Glyph-mask numbers: `docs/benchmarks/2026-12-08-glyph-mask.md`.
- End-to-end on `fixtures/manga-ja.png` (`hybrid` OCR + `gemma4:e4b`): 10.4 s
  total, OCR 2.7 s, translation 6.5 s, render 1.05 s, 7 groups.
