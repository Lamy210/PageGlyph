# ADR 0001 — Python + FastAPI for the local server

- Status: Accepted
- Date: 2026-12-08

## Context

PageGlyph needs OCR, image processing, PDF rendering, local LLM inference and a
compatible HTTP API. The team is small; time-to-working-vertical-slice matters.
Candidates: Rust (axum), Go, Node/TypeScript, Python/FastAPI.

## Decision

Use Python 3.11+ with FastAPI, Uvicorn and Pydantic. CPU-heavy work runs in a
thread pool; async is reserved for I/O and request handling.

## Consequences

- Immediate access to RapidOCR, Pillow, OpenCV, PDFium, MLX and OpenAI clients.
- Packaging via `uv`/wheel; Docker image is straightforward.
- Python GIL limits pure-Python throughput; OCR/inpainting release the GIL and
  model calls are serialised by design.
- A Rust core can replace hot paths later without changing the HTTP contract.
