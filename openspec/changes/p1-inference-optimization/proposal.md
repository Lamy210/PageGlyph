# P1 — OCR, translation model and performance optimization

## Why

P0 proves the pipeline. P1 makes it fast and accurate enough for daily use on a
24 GB Apple Silicon machine, and adds model management so non-experts can get a
good setup in one command.

## What changes

- Model registry/download manager for Hy-MT3 (Apache-2.0) and MLX conversion.
- Sensitive-language and glossary handling; translation memory.
- Rendered-image cache, job queue, PDF progress.
- Manga-specific OCR improvements: vertical column reconstruction, bubble
  detection, LaMa inpainting optional.
- Benchmark and quality harness with recorded results.
- Streaming and concurrent request handling.

## Acceptance

- [ ] Cold 1-page JA manga ≤4.5 s and warm cache ≤100 ms on M4 24 GB (currently 4.4 s cold / ~4 ms warm).
- [ ] Peak RSS ≤8 GB for default model.
- [ ] OCR fixture accuracy ≥95% (JA horizontal+vertical, EN).
- [ ] Translation quality report (chrF++/COMET-lite) vs baseline.
- [ ] 20-page PDF completes unattended with progress.
- [ ] Image cache hit avoids OCR/model work.
- [ ] `pageglyph models install recommended` works offline after download.
