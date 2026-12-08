# Layout grouping and typesetting — 2026-12-08

Synthetic, deterministic measurements on the development machine (Apple M4,
24 GB). They isolate the algorithms and do **not** include OCR or model time, so
they are reproducible anywhere and are not a claim about end-to-end latency on
real pages.

## Grouping: spatial index vs. all-pairs

`group_lines()` used to compare every OCR line with every other line. A dense
page of N lines is quadratic. The new implementation buckets lines into a grid
sized from the maximum merge gap, so it only compares spatial neighbours while
producing the same grouping result.

| Lines | Before (all-pairs) | After (spatial index) | Speed-up |
|---:|---:|---:|---:|
| 200 | 40.4 ms | 5.0 ms | 8× |
| 800 | 659.4 ms | 20.4 ms | 32× |
| 2,000 | 4,120.7 ms | 59.7 ms | 69× |
| 5,000 | not measured | 132.5 ms | — |

The 2,000-line case is a regression guard in `tests/test_grouping.py`
(asserts < 2 s, where the old code took ~4 s).

## Typesetting: no silently dropped text

When a translation did not fit even at `min_font_size`, the old horizontal
layout sliced the wrapped lines to the available height and discarded the rest.
For a 100×40 px box and a long English sentence it needed 5 lines but had room
for 4, so roughly one fifth of the translation disappeared.

The new flow:

1. Try the original box from the maximum font size down to `min_font_size`.
2. If it still does not fit, grow the box symmetrically into uniform
   background (a speech-bubble interior), stopping at artwork or the bubble
   outline.
3. If it still does not fit, shrink below `min_font_size` down to a 4 px floor.
4. Only if the box is pathologically small does it draw at the floor instead of
   truncating.

Measured on the same 100×40 px example: the box grew to 144×84 px and the full
sentence fit at the preferred minimum size (5 lines), with every character
preserved. `tests/test_render.py` asserts the character sequence is unchanged.

## Scope and limitations

- Measured with the system fonts available on macOS; absolute glyph metrics
  differ on other platforms, but the fit/no-fit behaviour and the character
  preservation test are platform-independent.
- Bubble growth is capped (≤ 35 % of the longer side, ≤ 120 px) to avoid
  crossing into neighbouring groups.
- Reading order now reads one column at a time when a clear vertical gutter
  exists (left-to-right for horizontal text, right-to-left for tategaki).
  Panel-level (nested) XY-cut ordering is still future work.
