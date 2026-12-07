# PageGlyph

## What we are building

PageGlyph is a local-first translation toolkit for content that is not plain
HTML text: images, screenshots, comic/manga pages, `<canvas>`, SVG text and
scanned PDFs. It ships as:

1. A local HTTP server with an **ImageTrans-compatible API** on port `51042`,
   an **OpenAI-compatible API**, and a native JSON API.
2. A local inference stack (OCR, translation, text removal, typesetting) that
   runs on Apple Silicon without cloud APIs.
3. Browser extensions for Chrome/Edge and Firefox that translate whole pages,
   images, canvas and SVG, with a reversible overlay.

The project is independent from all Schnee repositories. It is a public,
Apache-2.0 OSS project.

## Constraints

- **Local by default.** No telemetry, no external calls unless explicitly
  configured. API keys and document contents never enter logs or the repo.
- **License-clean.** Product code is Apache-2.0. Dependencies and model weights
  must be compatible with redistribution; restricted models are opt-in only.
- **Drop-in compatibility.** The official ImageTrans browser extension, Android
  client and scripts must work against PageGlyph's server without patches.
- **Apple Silicon first, not Apple-only.** OCR and the server must run on Linux;
  Metal/MLX and Vision are accelerators, never hard requirements.
- **Measured, not guessed.** Every performance or quality claim has a benchmark
  script and a recorded result under `docs/benchmarks/`.

## Users

- Readers of untranslated manga/comics/webtoons and image-heavy sites.
- People translating screenshots, scanned documents and PDFs locally.
- Developers integrating image translation into their own tools via HTTP.
- Privacy-sensitive users who cannot send documents to cloud APIs.

## Success criteria (v1.0)

| Area | Target |
|---|---|
| ImageTrans API | Official extension translates a page in one request; `/translate`, `/translateRegion`, `/list`, `/version` compatible |
| OCR | JA/ZH/KO/EN horizontal + vertical JA; ≥95% line accuracy on the internal fixture set |
| Translation | Fully offline via Hy-MT3 or Qwen3; no external API required |
| Speed | 1-page manga ≤3.5 s warm on M-series 24 GB (OCR+MT+render, 1.8B MT) |
| Memory | ≤8 GB peak for the default 1.8B 4-bit model |
| Privacy | No outbound connection in default mode; verified by test |
| Extensions | Chrome + Firefox; text, images, canvas, SVG; revert without reload |
| PDF | 20-page scanned PDF translated and rebuilt unattended |
| Quality | `pytest`, lint, type checks and benchmark CI green |

## Non-goals (v1)

- Cloud accounts, billing, hosted service.
- Training or fine-tuning models.
- Reimplementing the ImageTrans desktop UI.
- DRM circumvention or automatic downloading of paid content.
- Full desktop publishing fidelity (PSD export, advanced lettering).

## Repository layout

```
server/          Python package, API, pipeline
extension/       Chrome/Firefox extension source
openspec/        requirements and change proposals
docs/adr/        architecture decisions
docs/research/   license and technology research
docs/benchmarks/ measured results
scripts/         benchmarks, fixture generation, release helpers
```

## Working agreements

- Specs are the source of truth; update them with behaviour changes.
- P0/P1/P2 changes are proposed under `openspec/changes/` and merged with tests.
- Formatting: `ruff format`, `ruff check`; tests: `pytest`; extension: `pnpm test`.
- No secrets, personal data, or source documents in commits. Use fixtures with
  generated text only.
- Prefer upstream OSS over new code. New dependencies need a licence note.
