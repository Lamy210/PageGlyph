# CoreML execution provider PoC — Apple M4, 24 GB (2026-12-10)

Direct RapidOCR (PP-OCRv6 small, bundled) A/B on this machine:
CPU EP vs CoreML EP (`use_coreml=True`), warm (1 warm-up + 3 runs, median).

| Fixture | CPU | CoreML | Texts identical |
|---|---:|---:|---|
| manga-ja.png (900×1300) | 929 ms | 1,593 ms | yes |
| screenshot-mixed.png (1000×700) | 704 ms | 1,269 ms | yes |
| vertical-ja.png (700×1000) | 376 ms | 222 ms | yes |

## Findings

- Outputs are text-identical on all three fixtures.
- CoreML is **slower** on the two larger images (+71% / +80%) and faster only
  on the smallest. The recognizer's dynamic input shapes produce MIL
  "unbounded dimension" errors and CPU fallbacks during graph compilation.
- Verdict: **No-Go as the default provider.** Revisit only with static input
  shapes for the recognizer and a re-measurement. No production code changed.

PP-OCRv6 Tiny excludes Japanese/Korean recognition in the RapidOCR registry,
so it cannot replace Small for Japanese; Medium (~132 MiB download) remains a
future accuracy-ceiling PoC, not measured here.
