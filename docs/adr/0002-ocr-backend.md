# ADR 0002 — RapidOCR/PP-OCRv6 as the default OCR engine

- Status: Accepted
- Date: 2026-12-08

## Context

Requirements: Japanese (including vertical manga), Chinese, Korean, English;
offline; Apache-2.0-compatible; Apple Silicon and Linux; low memory.

Options researched: PP-OCRv6/PP-OCRv5 via RapidOCR or PaddleOCR, Apple Vision,
Tesseract `jpn_vert`, manga-ocr, Surya 2.5, PaddleOCR-VL, dots.ocr.

## Decision

Default to **PP-OCRv6 via RapidOCR + onnxruntime**. Keep Apple Vision and
Tesseract as selectable backends. Add PaddleOCR-VL / manga-ocr as P1 options.

Rationale: Apache-2.0 code and weights, one model covers 50 languages
(including Japanese), detects vertical columns, runs on CPU in roughly
0.1–0.8 s/page, and behaves the same on macOS and Linux. Vision is faster for
horizontal text but failed synthetic vertical Japanese and cannot be the only
engine. Tesseract `jpn_vert` is useful as a fallback but weaker overall.
PaddleOCR-VL is more accurate on complex layouts but 10–30× larger and slower;
it belongs behind an explicit option.

## Consequences

- ~100–300 MB of ONNX models downloaded on first use.
- Vertical reading order must be reconstructed from boxes (implemented).
- Apple Vision remains an opt-in speed path and a macOS fallback.
- We avoid OpenRAIL (Surya) and Tencent-restricted (HunyuanOCR) weights by
  default.
