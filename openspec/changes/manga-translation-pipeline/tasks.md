# Tasks — Manga Translation Pipeline

## P0: Core Pipeline
- [ ] Bubble detection integration (evaluate KOMA, manga-image-translator, PaddleOCR-VL)
- [ ] Serifu/onoma/narration classifier
- [ ] Glossary + translation memory schema (SQLite)
- [ ] Manual edit API for OCR/translation results
- [ ] Image restoration per-bubble (LaMa/MI-GAN evaluation)

## P1: Context & Batch
- [ ] Panel-level context window (prev/next panel reference)
- [ ] Character tracking across pages/chapters
- [ ] CBZ/ZIP/image-folder batch processor
- [ ] Side-by-side original vs translated view

## P2: Advanced
- [ ] Region-level re-translation and re-rendering
- [ ] Vertical typesetting improvement
- [ ] Low-resolution / decorative text handling
- [ ] Benchmark against Torii, Koharu, BallonsTranslator
