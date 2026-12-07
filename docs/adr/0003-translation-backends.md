# ADR 0003 — Translation backends and default model

- Status: Accepted
- Date: 2026-12-08

## Context

The translator must work offline, support JA↔EN/ZH/KO and long-tail languages,
fit a 24 GB Mac, and avoid licence traps. We also need to support users who
already run Ollama, LM Studio or another OpenAI-compatible server.

## Decision

Provide four backends:

1. **MLX in-process** (`mlx-lm`) for Apple Silicon, lazy-loaded and serialised.
2. **Ollama** via its OpenAI-compatible `/v1` endpoint, with model discovery.
3. **OpenAI-compatible** HTTP (LM Studio, llama.cpp, vLLM, mlx_lm.server).
4. **Identity** for OCR-only and tests.

`auto` order: explicit `base_url` → running Ollama → in-process MLX.

Recommended models:

- **Hy-MT3-1.8B / 7B** (Apache-2.0, translation-specialised, OCR-noise
  tolerant) as the first choice where available.
- **Qwen3-4B-Instruct-2507** (Apache-2.0) as the zero-friction MLX fallback.
- **Gemma 4 12B / E4B** (Apache-2.0) via Ollama for quality-first local use.
  Thinking must be disabled (`reasoning_effort: none` on Ollama). 12B is ~5×
  slower than Hy-MT3-1.8B on a manga page; E4B is the balanced choice.
- **Gemma 4 26B-A4B** only with a raised macOS GPU limit; not a default.
- TranslateGemma / Gemma Terms models only as opt-in user downloads.
- Never default to NLLB (CC-BY-NC), Tower (CC-BY-NC-SA), SakuraLLM
  (CC-BY-NC-SA) or Hunyuan-MT (region-restricted).

## Consequences

- Users can start with Ollama in one command or let PageGlyph download a small
  MLX model.
- Model quality is observable through the harness; swapping models is config.
- In-process MLX adds ~1–5 GB RSS depending on model; the 1.8B 4-bit tier keeps
  the default under 8 GB.
