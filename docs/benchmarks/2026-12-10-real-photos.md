# Real-photo evaluation (Wikimedia CC/PD) — 2026-12-10

Six licensed photographs under `fixtures/real/` (see manifest for per-file
source/license), resized to ≤1400px. Hand-transcribed reference text.
Hybrid OCR (EN), grouped CER, rule classifier, quad detection.

| Image | Expected | Predicted | CER | Quad |
|---|---|---|---:|---|
| card-1 (script name, printed company) | business_card | business_card | 0.047 | none |
| card-2 (halftone photo card) | business_card | business_card | 0.000 | approx |
| receipt-1 (thermal rolls, no text) | unknown | unknown | — | approx (false positive) |
| sign-1 (night street signs) | sign | document | 0.075 | approx |
| sign-2 (distant PETZHOLD) | sign | unknown | 0.000 | approx |
| book-1 (gold ornamental cover) | document | unknown | 1.000 (0 lines) | approx |

Raw results: `2026-12-10-real-results.json`.

## Findings

- Printed card text OCRs well (CER ≤0.047); cursive name reads "V. M. Wilsan".
- Company extraction missed uppercase "LTD." (case-sensitive hint check) —
  fixed. Postal regex matched phone substrings — fixed with digit/hyphen
  lookarounds. Short labelled phone numbers ("Phone: 1580") now classify as
  business cards via the label signal.
- Rounded-rectangle counting initially counted circular paper rolls; an
  extent ≥0.85 requirement excludes circles.
- Screenshot dark-top-band rule false-fired on night sky; it now also
  requires text inside the band.
- Quad detection fires `approx` on buildings/book covers (large contours).
  `detect_quad_detailed` exposes the method so callers can distrust
  low-confidence results; the hull fallback remains advisory only.
- Ornate gold gothic lettering ("Hanna") is not recognized at all by
  RapidOCR/Vision (0 lines) — a genuine OCR gap, not a classifier issue.
- Distant small sign text ("PETZHOLD") is read perfectly but classified
  `unknown` (single small line) — acceptable conservative fallback.

Synthetic-corpus classification remains Macro F1 1.0 after these changes.
