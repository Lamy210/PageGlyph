# P0 Design

## Component map

```
POST /translate ─┐
POST /api/v1/... ├─> Pipeline ─> OcrEngine ─> grouping ─> Translator ─> remove_text ─> draw_groups ─> encode
OpenAI /v1 ──────┘                                  │            │
                                                    └─ SQLite cache ─┘
```

## Key decisions

- **Python/FastAPI**: best access to OCR, Pillow, OpenCV, MLX and PDFium.
- **RapidOCR/PP-OCRv6 default**: Apache-2.0, vertical JA support, ONNX CPU,
  same behaviour on macOS/Linux. Vision/Tesseract are optional accelerators.
- **ImageTrans API as an interface**: implemented from public docs and raw HTTP
  observations; no GPL extension code is copied.
- **SQLite cache**: zero-service local store; WAL for concurrent readers.
- **Pillow typesetting**: deterministic, no browser needed; vertical CJK is
  glyph-by-glyph (no HarfBuzz vertical substitution yet).
- **OpenCV inpainting**: fast and license-clean; LaMa is a P1 upgrade.

## Request flow (`/translate`)

1. Parse form, enforce upload limits.
2. Decode image, EXIF-normalise, cap pixels.
3. Hash bytes + OCR settings → cache lookup.
4. OCR lines → group into bubbles → reading order.
5. Lookup translations by engine/model/lang/glossary + text; call model for
   misses in one JSON batch; fall back to per-segment on malformed output.
6. Build mask, fill flat regions, inpaint remaining pixels.
7. Fit text per group, render, encode JPEG.
8. Return `{success, img, imgMap, engine, model, elapsedMs}`.

## Failure modes

| Failure | Behaviour |
|---|---|
| No OCR backend | 200 `{success:false,message}` for ImageTrans; JSON error for native |
| No MT backend | Same; OCR-only still works |
| Model returns wrong count | Retry each segment, never shift |
| Provider timeout | `timeout` message/504 |
| Oversized image | 4xx before decode |
| Public bind without token | Refuse startup |

## Security

- Loopback bind by default; public mode requires token.
- No image URL fetching (SSRF avoidance).
- File paths restricted by public mode; data URIs preferred.
- No source text in logs.
- CORS is `*` only because the official extension requires it; no cookies or
  credentials are accepted.
