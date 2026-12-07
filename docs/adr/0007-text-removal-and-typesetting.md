# ADR 0007 — Text removal and typesetting

- Status: Accepted
- Date: 2026-12-08

## Context

Translated text must be readable and sit where the original was. Options:
browser-only overlay, Pillow drawing, Pango/HarfBuzz, full image editors,
generative inpainting.

## Decision

- Remove text with OpenCV: flat-colour fill when the ring around the group is
  uniform (speech bubbles), Telea/NS inpainting otherwise. LaMa ONNX is an
  optional P1 enhancement.
- Typeset with Pillow: fit-to-box search, word wrapping for spaced scripts,
  character wrapping with basic kinsoku for CJK, vertical columns for CJK
  targets, contrast-aware colour and outline.
- Expose `targetGeometry` and `direction` for clients that render overlays.

## Consequences

- No browser dependency; deterministic server output; works in CLI/PDF.
- Vertical CJK uses per-glyph placement, not HarfBuzz vertical substitutions;
  punctuation forms may be less refined than professional typesetting.
- Complex artwork may show inpainting artefacts; flat-region fill covers the
  most important manga case.
- The extension can opt out of server rendering (`withoutImage`) and draw text
  itself for crisp DOM overlays.
