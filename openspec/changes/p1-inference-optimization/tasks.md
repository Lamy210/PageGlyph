# P1 Tasks

## Models and inference

- [x] Model catalog with licence/size metadata
- [x] Model registry API with revision, languages, precision, quality and
  approved/experimental/gated status (`/api/v1/models`)
- [x] `pageglyph models list|install` (Ollama pull / MLX convert)
- [x] Hy-MT3 1.8B support via Ollama/GGUF and MLX conversion (manual model path)
- [x] Gemma 4 12B/E4B/26B-A4B catalogue + thinking-off handling (Ollama)
- [ ] MLX prompt cache / KV reuse for repeated system prompts
- [x] Optional CoreML execution provider for onnxruntime
- [ ] Apple Vision horizontal fast path + RapidOCR fallback orchestration
- [ ] Load/unload policy based on available unified memory

## Quality

- [ ] Bubble detection (lightweight ONNX) and per-bubble translation
- [ ] Vertical column reconstruction for Japanese
- [ ] Context from surrounding bubbles / page summary
- [x] Glossary CSV + term enforcement; cache key includes glossary
- [ ] Translation memory import/export (TMX)
- [x] Quality harness: token F1 + optional chrF++; first report recorded

## Performance

- [x] Rendered-image cache keyed by image+settings+target
- [ ] Parallel OCR for multi-image batches with bounded workers
- [ ] PDF job queue with progress and resume
- [ ] SQLite cache pruning and size caps
- [x] Benchmark suite: cold/warm, fixture set, memory
- [x] Recorded benchmark report in `docs/benchmarks/`


## Inpainting

- [ ] LaMa ONNX optional backend (Apache-2.0)
- [ ] Mask quality improvements (stroke/antialiasing)
- [ ] Screentone preservation tests

## Reliability

- [ ] Provider contract tests (Ollama, LM Studio, vLLM)
- [ ] Retry/backoff and circuit breaker metrics
- [x] Crash-safe cache writes
- [ ] Long-run soak test (500 images)


## Added from manga-translation-pipeline + adaptive-inference-engine proposals
- [ ] Adaptive Inference Engine: content-type-based model selection (Fast/Balanced/Quality/LowMemory)
- [ ] Bubble-level OCR + translation + restoration pipeline integration
- [ ] Serifu/onoma/narration classifier implementation
- [ ] Glossary + translation memory schema (SQLite)
- [ ] LaMa/MI-GAN image restoration evaluation for per-bubble processing
- [ ] Panel-level context window (prev/next panel reference)
