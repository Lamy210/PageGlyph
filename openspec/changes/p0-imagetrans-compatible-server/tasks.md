# P0 Tasks

## 1. Repository and governance

- [x] Apache-2.0 LICENSE, NOTICE, README, SECURITY, CONTRIBUTING, CODE_OF_CONDUCT
- [x] `.gitignore`, `.editorconfig`, CI workflow
- [x] OpenSpec project and capability specs
- [x] ADRs for stack, OCR, MT, cache, compatibility, typesetting

## 2. Server foundation

- [x] `pyproject.toml`, Python 3.11+ package, FastAPI factory
- [x] Config via TOML + `PAGEGLYPH_*` env, secret redaction
- [x] Local loopback default, public-bind guard, optional bearer token
- [x] Structured logging without document content
- [x] `/healthz`, `/metrics`, `/api/v1/health`, `/api/v1/config`

## 3. Image pipeline

- [x] Safe image decoding (data URI, base64, path), size/pixel limits
- [x] OCR abstraction + RapidOCR backend
- [x] Apple Vision backend (optional)
- [x] Tesseract backend (optional)
- [x] Bubble/paragraph grouping, reading order, vertical detection
- [x] Batched JSON translation with per-segment fallback
- [x] Flat-region fill + OpenCV inpainting
- [x] Auto font sizing, word/CJK wrapping, vertical CJK, contrast colours
- [x] Render to JPEG/PNG/WebP and `imgMap`

## 4. Translation backends

- [x] MLX in-process backend with lazy load and lock
- [x] Ollama backend with model discovery
- [x] OpenAI-compatible backend with retries and external-host guard
- [x] ImageTrans `apis` per-request override
- [x] Identity backend for OCR-only and tests

## 5. ImageTrans compatibility

- [x] `/translate` form contract, `withoutImage`, `type=html`, JSONP
- [x] `/translateRegion` region map
- [x] `/list`, `/version`, `/stats`, `/image`
- [x] CORS + `Access-Control-Allow-Private-Network`
- [x] `/settings`, `/translator`, `/scantranslator`, `/index`
- [x] Desktop WebSocket relay (`set_name_and_password`, `Translate`) — P0 stretch
- [x] Real official-extension connection test recorded — manual checklist → `docs/manual-verification-p0.md` §1

## 6. Native API and UI

- [x] `/api/v1/translate/text`, `/translate/image`, `/ocr`, `/translate/pdf`, `/translate/batch`
- [x] `/api/v1/cache/stats`, `/cache/clear`
- [x] Workbench UI (image, text, PDF, settings)
- [x] CLI

## 7. Tests and release

- [x] Unit tests for parsers, grouping, cache, config, licence-safe mocks
- [x] API contract tests with fake OCR/translator
- [x] Integration test with real RapidOCR on CI macOS
- [x] Real-model translation test (MLX) recorded → `docs/manual-verification-p0.md` §2
- [x] Package build + Dockerfile
- [x] v0.1.0 GitHub release

## Verification commands

```bash
pytest -q
pageglyph doctor
pageglyph translate fixture.png -s ja -t en -o out --json
curl -F src=@fixture.png localhost:51042/translate
```
