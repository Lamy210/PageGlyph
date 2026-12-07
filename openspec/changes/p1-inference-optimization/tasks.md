# P1 Tasks

## Models and inference

- [ ] Model catalog with licence/size/hash metadata
- [ ] `pageglyph models list|install|remove`; resume downloads; offline mode
- [x] Hy-MT3 1.8B support via Ollama/GGUF and MLX conversion (manual model path)
- [ ] MLX prompt cache / KV reuse for repeated system prompts
- [ ] Optional CoreML execution provider for onnxruntime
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
- [ ] Crash-safe cache writes
- [ ] Long-run soak test (500 images)
