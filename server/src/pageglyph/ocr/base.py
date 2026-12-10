"""OCR engine interface and shared preprocessing."""

from __future__ import annotations

import math
import re
import time
from abc import ABC, abstractmethod
from collections.abc import Iterable

from PIL import Image, ImageOps

from pageglyph.core.lang import is_cjk_language
from pageglyph.core.types import OcrResult, Rect, TextLine

#: Bump when preprocessing that changes OCR output (tiling, filtering,
#: orientation) changes.  It is part of the OCR cache key.
OCR_PREPROCESS_VERSION = 1


class OcrEngine(ABC):
    name: str = "unknown"
    #: Diagnostics from the most recent engine call (raw box counts and drop
    #: reasons).  Updated by concrete engines; {} until the first call.
    last_diagnostics: dict = {}  # noqa: RUF012 - replaced (never mutated) per instance

    @property
    def cache_identity(self) -> str:
        """Stable model/runtime revision for cache keys.

        Backends with an identifiable model or runtime override this.  An empty
        value means the engine name and settings are the only identity.
        """
        return ""

    @property
    def available(self) -> bool:
        return True

    @abstractmethod
    def _recognize(self, image: Image.Image, languages: list[str]) -> OcrResult: ...

    def recognize(
        self, image: Image.Image, languages: list[str], *, max_side: int = 3000
    ) -> OcrResult:
        started = time.perf_counter()
        if _needs_tiling(image, max_side):
            result = self._recognize_tiled(image, languages, max_side=max_side)
        else:
            prepared, scale = prepare_image(image, max_side=max_side)
            result = self._recognize(prepared, languages)
            if scale != 1.0:
                for line in result.lines:
                    line.rect = scale_rect(line.rect, scale)
                    line.polygon = [(x * scale, y * scale) for x, y in line.polygon]
        result.lines.sort(key=lambda line: reading_order_key(line, languages))
        result.elapsed_ms = (time.perf_counter() - started) * 1000
        return result

    def _recognize_tiled(
        self, image: Image.Image, languages: list[str], *, max_side: int
    ) -> OcrResult:
        """OCR long webtoon strips / wide screenshots in native-resolution tiles.

        Downscaling a 690×8785 strip to a 3000 px longest side makes comic caps
        only a few pixels high and produces B/E-style substitutions.  Splitting
        along the long axis keeps glyphs at native resolution; overlapping tiles
        and an IoU dedupe handle lines that cross a seam.
        """
        width, height = image.size
        vertical = height >= width
        tile_size = max(900, min(max_side, (width if vertical else height) * 4))
        overlap = max(80, min(200, tile_size // 15))
        step = max(1, tile_size - overlap)
        lines: list[TextLine] = []
        engine_names: set[str] = set()
        end = height if vertical else width
        starts = list(range(0, max(1, end - tile_size), step))
        if not starts:
            starts = [0]
        elif starts[-1] + tile_size < end:
            starts.append(max(0, end - tile_size))
        for start in starts:
            if vertical:
                crop = image.crop((0, start, width, min(height, start + tile_size)))
            else:
                crop = image.crop((start, 0, min(width, start + tile_size), height))
            prepared, scale = prepare_image(crop, max_side=max_side)
            part = self._recognize(prepared, languages)
            engine_names.add(part.engine)
            for line in part.lines:
                if scale != 1.0:
                    line.rect = scale_rect(line.rect, scale)
                    line.polygon = [(x * scale, y * scale) for x, y in line.polygon]
                if vertical:
                    line.rect = Rect(
                        line.rect.x, line.rect.y + start, line.rect.width, line.rect.height
                    )
                    line.polygon = [(x, y + start) for x, y in line.polygon]
                else:
                    line.rect = Rect(
                        line.rect.x + start, line.rect.y, line.rect.width, line.rect.height
                    )
                    line.polygon = [(x + start, y) for x, y in line.polygon]
                lines.append(line)
        lines = _dedupe_lines(lines)
        if getattr(self, "line_reocr", False) and lines:
            lines = self._refine_tiled_lines(image, languages, lines)
        return OcrResult(lines=lines, engine="tiled:" + "+".join(sorted(engine_names)))

    def _refine_tiled_lines(
        self, image: Image.Image, languages: list[str], lines: list[TextLine]
    ) -> list[TextLine]:
        """Re-OCR individual Latin lines with a tight crop.

        Whole-strip detection gives the recogniser too much context; small caps
        can become B/E substitutions.  A crop with the line and a small pad is
        more accurate.  Japanese/CJK-only lines are skipped because their
        column orientation is already handled by the full strip.
        """
        refined: list[TextLine] = []
        for line in lines:
            if not re.search(r"[A-Za-z]", line.text) or line.rect.height > 96:
                refined.append(line)
                continue
            pad = max(3, line.rect.height // 3)
            rect = line.rect.expand(pad)
            crop = image.crop(
                (
                    max(0, rect.x),
                    max(0, rect.y),
                    min(image.width, rect.right),
                    min(image.height, rect.bottom),
                )
            )
            if crop.width < 8 or crop.height < 8:
                refined.append(line)
                continue
            try:
                part = self._recognize(crop, languages)
            except Exception:
                refined.append(line)
                continue
            if len(part.lines) != 1:
                refined.append(line)
                continue
            candidate = part.lines[0]
            if candidate.text.strip() and candidate.score >= line.score - 0.03:
                line.text = candidate.text.strip()
                line.score = candidate.score
                line.direction = candidate.direction
            refined.append(line)
        return refined


def _needs_tiling(image: Image.Image, max_side: int) -> bool:
    if max_side <= 0:
        return False
    width, height = image.size
    if width <= 0 or height <= 0:
        return False
    long_side, short_side = max(width, height), min(width, height)
    return long_side > max_side and long_side > short_side * 2.0


def _dedupe_lines(lines: list[TextLine]) -> list[TextLine]:
    kept: list[TextLine] = []
    for line in sorted(lines, key=lambda item: item.score, reverse=True):
        if any(box_iou(line.rect, other.rect) >= 0.55 for other in kept):
            continue
        kept.append(line)
    return kept


def prepare_image(image: Image.Image, *, max_side: int) -> tuple[Image.Image, float]:
    """Normalise orientation, colour mode and size.

    Returns the prepared image and the scale factor needed to map boxes back.
    """
    prepared = ImageOps.exif_transpose(image)
    if prepared.mode not in {"RGB", "L"}:
        background = Image.new("RGB", prepared.size, (255, 255, 255))
        if prepared.mode in {"RGBA", "LA"}:
            background.paste(prepared.convert("RGB"), mask=prepared.getchannel("A"))
            prepared = background
        else:
            prepared = prepared.convert("RGB")
    elif prepared.mode == "L":
        prepared = prepared.convert("RGB")
    longest = max(prepared.size)
    if longest > max_side > 0:
        scale = max_side / longest
        prepared = prepared.resize(
            (max(1, round(prepared.width * scale)), max(1, round(prepared.height * scale))),
            Image.Resampling.LANCZOS,
        )
        return prepared, 1 / scale
    return prepared, 1.0


def scale_rect(rect: Rect, scale: float) -> Rect:
    return Rect(
        round(rect.x * scale),
        round(rect.y * scale),
        round(rect.width * scale),
        round(rect.height * scale),
    )


def is_vertical_box(rect: Rect, text: str, languages: Iterable[str]) -> bool:
    lang_list = list(languages)
    cjk_hint = any(is_cjk_language(lang) for lang in lang_list) or any(
        "\u3040" <= ch <= "\u9fff" for ch in text
    )
    if not cjk_hint:
        return False
    return rect.height > rect.width * 1.35


def reading_order_key(line: TextLine, languages: Iterable[str]) -> tuple[int, int, int]:
    # Horizontal text: rows first. Vertical CJK: columns right-to-left.
    if line.direction == "vertical":
        return (0, -line.rect.right, line.rect.y)
    cjk = any(is_cjk_language(lang) for lang in languages)
    if cjk:
        return (1, line.rect.y, line.rect.x)
    return (1, line.rect.y, line.rect.x)


def group_words_into_lines(words: list[TextLine], *, y_tolerance: int = 8) -> list[TextLine]:
    """Merge word-level boxes that share a baseline into text lines."""
    if not words:
        return []
    rows: list[list[TextLine]] = []
    for word in sorted(words, key=lambda w: (w.rect.y, w.rect.x)):
        placed = False
        for row in rows:
            anchor = row[0].rect
            overlap = min(anchor.bottom, word.rect.bottom) - max(anchor.y, word.rect.y)
            if overlap > min(anchor.height, word.rect.height) * 0.5:
                row.append(word)
                placed = True
                break
        if not placed:
            rows.append([word])
    lines: list[TextLine] = []
    for row in rows:
        row.sort(key=lambda w: w.rect.x)
        text = " ".join(w.text for w in row if w.text)
        rect = row[0].rect
        for word in row[1:]:
            rect = rect.union(word.rect)
        lines.append(
            TextLine(
                text=text,
                rect=rect,
                polygon=[],
                score=sum(w.score for w in row) / len(row),
                direction="horizontal",
            )
        )
    return lines


def estimate_vertical(text: str, rect: Rect) -> bool:
    return (
        bool(text)
        and rect.height > rect.width * 1.35
        and any("\u3040" <= ch <= "\u9fff" for ch in text)
    )


def clamp_box(rect: Rect, width: int, height: int) -> Rect:
    x1 = max(0, min(width - 1, rect.x))
    y1 = max(0, min(height - 1, rect.y))
    x2 = max(x1 + 1, min(width, rect.right))
    y2 = max(y1 + 1, min(height, rect.bottom))
    return Rect(x1, y1, x2 - x1, y2 - y1)


def polygon_area(points: list[tuple[float, float]]) -> float:
    if len(points) < 3:
        return 0.0
    total = 0.0
    for index, (x1, y1) in enumerate(points):
        x2, y2 = points[(index + 1) % len(points)]
        total += x1 * y2 - x2 * y1
    return abs(total) / 2


def box_iou(a: Rect, b: Rect) -> float:
    x1 = max(a.x, b.x)
    y1 = max(a.y, b.y)
    x2 = min(a.right, b.right)
    y2 = min(a.bottom, b.bottom)
    inter = max(0, x2 - x1) * max(0, y2 - y1)
    if inter == 0:
        return 0.0
    return inter / (a.area + b.area - inter)


def distance(a: Rect, b: Rect) -> float:
    dx = max(0, max(a.x, b.x) - min(a.right, b.right))
    dy = max(0, max(a.y, b.y) - min(a.bottom, b.bottom))
    return math.hypot(dx, dy)
