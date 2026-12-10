# Translation batch-size A/B — Hy-MT3 via Ollama (2026-12-10)

Same warm model, same process, 24 JA→EN segments, two runs per setting
(median shown). Positional contract (segment IDs off).

| Batch size | Median wall time | Runs | Eval tokens (last run) |
|---:|---:|---|---:|
| 4 | 9,018 ms | 9,411 / 8,624 | 219 |
| 8 | 8,959 ms | 8,792 / 9,126 | 211 |
| 16 | 8,617 ms | 8,998 / 8,235 | 212 |
| 32 | 8,965 ms | 9,419 / 8,511 | 206 |

All settings are within run-to-run noise; prompt-eval time shrinks with larger
batches but decode dominates. **No default change**: the current Ollama batch
size (12) sits inside the flat region. Chunking by `max_input_chars` remains
the operative limit for long pages.
