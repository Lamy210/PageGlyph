# Glyph mask refinement — 2026-12-08

The text-removal mask used to keep every pixel far from the local median
colour. On a clean bubble that is correct, but on textured backgrounds it also
masks screentone and gradients, which the inpainter then smears.

The new mask thresholds both polarities with Otsu, drops large background
components and tiny noise, and keeps compact glyph components (technique
independently reimplemented from comic-translate and koharu, both
Apache-2.0). It falls back to the old contrast mask when the box is blank or
low-contrast.

Measurements are the raw pre-dilation mask area inside the OCR box.

| Input | Box | Old mask | New mask | Change |
|---|---:|---:|---:|---:|
| `fixtures/manga-ja.png` (13 OCR lines) | page 1,170,000 px | 23,909 px (2.04 %) | 24,947 px (2.13 %) | +4.3 % |
| Procedural noise background | 16,200 px | 13,846 px (85.5 %) | 4,939 px (30.5 %) | **−64.3 %** |
| Procedural gradient background | 16,200 px | 8,205 px (50.6 %) | 5,615 px (34.7 %) | **−31.6 %** |

Interpretation:

- On clean artwork the two masks are equivalent (the small increase is extra
  antialiased edge coverage, not background).
- On screentone-like noise and gradients the new mask keeps roughly a third of
  the area, so less artwork is erased and less texture is invented.
- The OCR fixture measurement uses RapidOCR; the noise/gradient cases are
  deterministic synthetic images with no model, so they are reproducible
  anywhere.
- Failure mode: a compact piece of artwork inside a loose OCR box can still be
  kept. The mask only drops large/background components; it is not a semantic
  text detector.
