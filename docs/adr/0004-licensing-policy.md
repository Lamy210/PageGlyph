# ADR 0004 — Apache-2.0 licence and dependency policy

- Status: Accepted
- Date: 2026-12-08

## Context

PageGlyph is a public OSS project. ImageTrans is proprietary; its browser
extension is GPLv2. Some OCR/MT models carry non-commercial or region-limited
licences. Licence mistakes are expensive to undo after release.

## Decision

- Project code: **Apache-2.0**.
- Allowed runtime dependencies: Apache-2.0, MIT, BSD-2/3, ISC, MPL-2.0
  (file-level), OFL.
- Strong copyleft (GPL/AGPL) is not linked into the server. Optional external
  CLIs may be invoked as separate processes and are documented as optional.
- Model weights: default downloads must be Apache-2.0/MIT/BSD-compatible.
  Restricted weights require explicit user action, a licence notice and must
  not be redistributed by PageGlyph.
- ImageTrans compatibility is implemented clean-room from public HTTP docs and
  observations. No GPL extension code is copied; only interfaces are matched.
- `NOTICE` records upstream projects; CI includes a dependency licence check.

## Consequences

- PyMuPDF (AGPL) and Poppler (GPL) are excluded; PDFium + pdfplumber are used.
- IOPaint/LaMa can be added only with verified Apache/MIT weights.
- The official ImageTrans extension can connect, but PageGlyph does not claim
  affiliation or ship its code.
