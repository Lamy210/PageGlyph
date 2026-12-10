# Alternative detector + NDLOCR-Lite PoCs — 2026-12-10

## CRAFT detector (EasyOCR ONNX, runemic-ai/easyocr-onnx, Apache-2.0)

`craft.onnx` (83MB, SHA from HF hub) run directly via ONNX Runtime with
EasyOCR preprocessing (RGB, ImageNet normalisation, 1.5x mag ratio):

| Image | Score max | Frac > 0.5 | Activation centroid |
|---|---:|---:|---|
| book-1 (ornamental cover) | 0.94 | 0.0046 | (0.54, 0.33) — the title area |
| card-1 (vintage card) | 0.99 | 0.0218 | (0.43, 0.60) |
| vertical-ja (synthetic) | 0.99 | 0.0142 | (0.54, 0.42) |

PP-OCR detection returns **0 raw boxes** on book-1; CRAFT's score map fires
precisely on the title. Detection headroom exists, but recognition is the
bottleneck for Fraktur lettering (PP-OCR rec and Manga OCR both garble it),
so a detector swap alone does not recover the text. Full box decoding
(EasyOCR's CRAFT post-processing) was not integrated; recorded as future
work for natural-scene text where the recognizer can succeed.

(Input layout note: feeding BGR instead of RGB silently produces ~0 scores
everywhere — verified during the PoC.)

## NDLOCR-Lite v2 (CC BY 4.0; DEIMv2 Apache-2.0, DINOv3 backbone terms)

Installed from PyPI into an isolated venv (`uv venv`, onnxruntime CPU,
models ~150MB total: DEIM-S detector + PARSeq tiny recognizers).
CLI runs (including model load):

| Image | Time | Result |
|---|---:|---|
| vertical-ja.png | ~11s cold | Perfect 3 lines, correct R-to-L order |
| JaWildText handwriting-00 | 4.1s | Perfect Japanese handwriting transcription |
| Swiss receipt | 6.0s | Near-perfect incl. totals/date/contacts |
| Vintage card | 5.8s | Perfect incl. script name misread identically ("Wilsan") |
| 1918 cursive note | 7.1s | Partial garbage on cursive lines |
| Book cover | 2.6s | Empty (detector also finds nothing) |

NDLOCR-Lite is strong for Japanese documents/handwriting, but it is a
heavy separate application (PyPI package pulls GUI/reporting deps, models
download from lab.ndl.go.jp, CLI/JSON output contract differs). It is not
integrated as a server backend in this slice; a future optional
`pageglyph[ndl]` with direct ONNX sessions (DEIM + PARSeq) would need its
own dependency/licence review. PP-OCR remains the default path.
