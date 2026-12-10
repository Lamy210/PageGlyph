# ADR 0013 — Opt-in image analysis, rectification and field extraction

- Status: Accepted
- Date: 2026-12-10

## Context

Photographed documents (cards, receipts, pages at an angle) need quality
metrics, quadrilateral rectification, deskew and structured field extraction.
None of these should change the default OCR path without measured benefit:
PP-OCRv6 already tolerates moderate skew (8° rotation did not change grouped
CER on the manga fixture).

## Decision

Add three opt-in utilities under the existing OpenCV/Pillow stack:

- `image/analysis.py`: scale-normalized quality profile (blur, contrast,
  noise, edge density, polarity) with advisory flags. Surfaced on the
  diagnostics endpoint; never rejects input.
- `image/document.py`: largest-quadrilateral detection with perspective warp
  (source coordinates preserved via the homography) and Hough/minAreaRect
  hybrid deskew, clamped to ±15°.
- `core/fields.py`: rule-based field extraction (company, postal code, phone,
  email, date, total) with per-field line provenance. Absent fields are
  omitted, never inferred.

## Consequences

- Callers can measure CER with/without rectification before enabling it.
- Diagnostics responses gain `imageProfile` and `fields` (additive).
- No new dependencies, models or network calls. ML-based document layout
  models (PP-DocLayout, PicoDet, RT-DETR) remain future PoCs behind measured
  need, with licence checks before any redistribution.
