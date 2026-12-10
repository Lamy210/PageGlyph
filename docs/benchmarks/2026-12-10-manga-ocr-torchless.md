# Manga-OCR (torchless ONNX) PoC — 2026-12-10

`liksunrice/manga-ocr-torchless` (Apache-2.0 code) with
`mayocream/manga-ocr-onnx` weights (~400MB auto-download), CPU EP, run from a
scratch clone against the project venv (onnxruntime + transformers already
present; jaconv/fugashi/unidic-lite added locally for the PoC only).

Oracle-crop results (recognizer only; no detector included):

| Crop | GT | Output |
|---|---|---|
| Vertical bubble 2 | 右から左へ読みます | 右から左へ読みます。それでも |
| Vertical bubble 1 | 日本語の縦書きです | 日本語の縦書きです．．．． |
| Horizontal bubble | これはテスト用の画像です | これはテスト用の画像です |
| Handwritten line (EN cursive) | Mr. Thompson City #4658 | やっぱり、(JP model — wrong language) |
| Book title crop | Hanna | ．．．． (dots) |

Japanese manga crops are read accurately (~250ms/crop CPU) including
vertical text without rotation, but with hallucinated tails on some crops.
PP-OCRv6 already scores CER 0.0–0.05 on the synthetic verticals, so there is
no measurable headroom on available data to justify a ~400MB model plus
detector-crop plumbing. **Not adopted**; revisit if real manga pages with
PP-OCR failures are added to the corpus.
