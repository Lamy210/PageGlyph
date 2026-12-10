# Deskew PoC — Apple M4 (2026-12-10)

`fixtures/manga-ja.png` rotated −8° (Pillow), RapidOCR, grouped CER:

| Variant | CER |
|---|---:|
| Original | 0.025 |
| Rotated −8° | 0.019 |
| Rotated + estimated correction (+8.14°) | 0.019 |

The Hough-based estimator recovers the angle accurately, but PP-OCRv6 is
already robust at 8°, so deskew is **not** inserted into the default path.
`image/document.py` provides detection/rectification/deskew as opt-in
utilities with the original preserved by callers.
