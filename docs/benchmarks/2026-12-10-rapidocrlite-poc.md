# RapidOCRLite PoC — 2026-12-10

`RapidOCRLite==5.0.0a17` (alpha, PyPI wheel, import name `rapidocr`, native
engine) in an isolated venv vs the bundled RapidOCR (ONNX Runtime CPU),
same PP-OCRv6 small models. Warm median of 3:

| Image | RapidOCR (ORT CPU) | RapidOCRLite | Texts |
|---|---:|---:|---|
| manga-ja.png | 929ms | 937ms | identical lines |
| vertical-ja.png | 376ms | 214ms | identical (native order differs; engine sort applies either way) |
| card-1.jpg (real) | — | 343ms | reads script name correctly ("W. M. Wilson") |

No Pareto win on the manga benchmark (detector-bound), and the package is an
alpha (`5.0.0a17`) drop-in replacement for a stable dependency. **Not
adopted**; revisit when a stable release shows a measurable gain.

# Receipt deskew measurement — 2026-12-10

Skewed CORD receipts (cord-0004/0007/0009): `estimate_skew` returns
−0.8°/+0.9°/−0.3° (near-zero — the difficulty is faded thermal print and
baseline drift across the page, not global rotation). Deskewing by the
estimated angle does not change CER or grouping. Virtual (coordinate-only)
deskew was therefore not implemented: there is no global slant to correct
on these failures, and per-line baseline drift is a layout-model problem,
not a rotation problem.
