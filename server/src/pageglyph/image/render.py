"""Translated-text typesetting.

The goal is readable text that fits the original area: automatic font sizing,
word/character wrapping, horizontal Latin and vertical CJK layouts, and a
contrast-aware colour choice.  Rendering is deliberately self-contained so the
server works without a browser or a full desktop publishing stack.
"""

from __future__ import annotations

import logging
import math
import re
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from pageglyph.config import ImageSettings
from pageglyph.core.lang import is_cjk_language
from pageglyph.core.types import Rect, TextGroup

log = logging.getLogger(__name__)

#: Characters that may not start a new line (Japanese kinsoku shori subset).
NO_LINE_START = set("、。，．, .!?！？：；:;）)]}』」】〕》〉ー…‥・～")
#: Characters that may not end a line.
NO_LINE_END = set("（([{『「【〔《〈")

_FONT_CANDIDATES_CJK = [
    "/System/Library/Fonts/AquaKana.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    "/System/Library/Fonts/ヒラギノ角ゴシック W3.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansJP-Regular.otf",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/google-noto-cjk/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/fonts-japanese-gothic.ttf",
    "C:/Windows/Fonts/YuGothM.ttc",
    "C:/Windows/Fonts/msgothic.ttc",
]
_FONT_CANDIDATES_LATIN = [
    "/System/Library/Fonts/Helvetica.ttc",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "C:/Windows/Fonts/arial.ttf",
    "C:/Windows/Fonts/segoeui.ttf",
]


@lru_cache(maxsize=64)
def _load_font(path: str, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    try:
        return ImageFont.truetype(path, size)
    except OSError:
        return ImageFont.load_default(size=size)


def resolve_font(settings: ImageSettings, *, cjk: bool) -> str:
    if settings.font_path:
        return settings.font_path
    candidates = (
        _FONT_CANDIDATES_CJK + _FONT_CANDIDATES_LATIN
        if cjk
        else _FONT_CANDIDATES_LATIN + _FONT_CANDIDATES_CJK
    )
    for candidate in candidates:
        if Path(candidate).is_file():
            return candidate
    return ""


def font_for(
    settings: ImageSettings, size: int, *, cjk: bool
) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    path = resolve_font(settings, cjk=cjk)
    if path:
        return _load_font(path, size)
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # Pillow < 10.1
        return ImageFont.load_default()


def draw_groups(
    image: Image.Image,
    groups: list[TextGroup],
    settings: ImageSettings,
    *,
    target_lang: str,
) -> list[TextGroup]:
    """Draw translated text for every group and update target geometry."""
    draw = ImageDraw.Draw(image, "RGBA")
    rgb = image.convert("RGB")
    for group in groups:
        text = group.target.strip()
        if not text:
            group.target_rect = group.rect
            continue
        target_rect = _target_rect(group.rect, image.size, settings)
        if group.direction == "vertical" and not is_cjk_language(target_lang):
            target_rect = _expand_to_bubble(rgb, target_rect)
        group.target_rect = target_rect
        cjk = is_cjk_language(target_lang) or _contains_cjk(text)
        vertical = _use_vertical(group, text, target_lang)
        if settings.text_plate:
            _draw_plate(draw, target_rect, image, settings.plate_opacity)
        fill, stroke = _colors(rgb, group, settings)
        if vertical:
            _draw_vertical(draw, text, target_rect, settings, fill, stroke, cjk=True)
        else:
            _draw_horizontal(draw, text, target_rect, settings, fill, stroke, cjk=cjk)
    return groups


def _target_rect(rect: Rect, size: tuple[int, int], settings: ImageSettings) -> Rect:
    # Keep translated text within the original text area.  Expanding into the
    # artwork (or a bubble border) produces stray glyphs and white outlines;
    # a small inset is safer, and the font fitter shrinks long translations.
    pad_x = max(1, int(rect.width * 0.02))
    pad_y = max(1, int(rect.height * 0.02))
    x1 = max(0, rect.x + pad_x)
    y1 = max(0, rect.y + pad_y)
    x2 = min(size[0], rect.right - pad_x)
    y2 = min(size[1], rect.bottom - pad_y)
    return Rect(x1, y1, max(1, x2 - x1), max(1, y2 - y1))


def _expand_to_bubble(image: Image.Image, rect: Rect) -> Rect:
    """Give a horizontal translation of a vertical column room to breathe.

    A tategaki column is narrow; rendering an English sentence in that exact
    strip produces one letter per line.  Scan the row at the column's centre
    until the bubble outline/background changes and use that interior width.
    """
    import numpy as np

    array = np.asarray(image)
    height, width = array.shape[:2]
    y = min(height - 1, max(0, rect.y + rect.height // 2))
    row = array[y].astype(np.int16)
    # Background sample just outside the column, then scan outwards.
    left_sample = row[max(0, rect.x - 6) : max(1, rect.x - 1)]
    right_sample = row[min(width - 1, rect.right + 1) : min(width, rect.right + 6)]
    sample = (
        np.concatenate([left_sample, right_sample]) if len(left_sample) + len(right_sample) else row
    )
    background = np.median(sample, axis=0).astype(np.int16)

    def distance(x: int) -> float:
        return float(np.max(np.abs(row[x] - background)))

    x1 = rect.x
    while x1 > 0 and distance(x1 - 1) < 45:
        x1 -= 1
        if rect.x - x1 > width * 0.4:
            break
    x2 = rect.right
    while x2 < width - 1 and distance(x2 + 1) < 45:
        x2 += 1
        if x2 - rect.right > width * 0.4:
            break
    if x2 - x1 < rect.width * 1.4:
        return rect
    return Rect(x1 + 2, rect.y, max(rect.width, x2 - x1 - 4), rect.height)


def _use_vertical(group: TextGroup, text: str, target_lang: str) -> bool:
    if not is_cjk_language(target_lang):
        return False
    if group.direction != "vertical":
        return False
    return group.rect.height >= group.rect.width * 1.15


def _colors(
    image: Image.Image, group: TextGroup, settings: ImageSettings
) -> tuple[tuple[int, int, int, int], tuple[int, int, int, int]]:
    height, width = image.height, image.width
    rect = group.rect
    x1, y1 = max(0, rect.x), max(0, rect.y)
    x2, y2 = min(width, rect.right), min(height, rect.bottom)
    if x2 <= x1 or y2 <= y1:
        return (0, 0, 0, 255), (255, 255, 255, 255)
    region = np.asarray(image.crop((x1, y1, x2, y2))).reshape(-1, 3)
    if region.size == 0:
        return (0, 0, 0, 255), (255, 255, 255, 255)
    luminance = 0.2126 * region[:, 0] + 0.7152 * region[:, 1] + 0.0722 * region[:, 2]
    # Text is the extreme tail; pick black on light backgrounds and vice versa.
    dark = float(np.percentile(luminance, 10))
    light = float(np.percentile(luminance, 90))
    if dark < 110 and light > 140:
        fill = (0, 0, 0, 255)
        stroke = (255, 255, 255, 210)
    elif light < 120:
        fill = (255, 255, 255, 255)
        stroke = (0, 0, 0, 210)
    else:
        fill = (17, 17, 17, 255)
        stroke = (255, 255, 255, 200)
    # Preserve saturated original text colours (e.g. red sound effects).
    chroma = region.max(axis=1).astype(np.int16) - region.min(axis=1).astype(np.int16)
    saturated = region[chroma > 60]
    if len(saturated) > max(12, len(region) * 0.01):
        median = np.median(saturated, axis=0).astype(int)
        if median.max() - median.min() > 50:
            fill = (int(median[0]), int(median[1]), int(median[2]), 255)
            stroke = (255, 255, 255, 210) if sum(median) < 420 else (0, 0, 0, 210)
    return fill, stroke


def _draw_plate(draw: ImageDraw.ImageDraw, rect: Rect, image: Image.Image, opacity: int) -> None:
    region = np.asarray(image.convert("RGB").crop((rect.x, rect.y, rect.right, rect.bottom)))
    colour = (255, 255, 255) if region.size == 0 or region.mean() > 127 else (0, 0, 0)
    draw.rounded_rectangle(
        [rect.x, rect.y, rect.right, rect.bottom],
        radius=max(2, min(rect.width, rect.height) // 12),
        fill=(*colour, max(0, min(255, opacity))),
    )


def _wrap_horizontal(text: str, font: ImageFont.ImageFont, max_width: int) -> list[str]:
    measured = _font_height(font)
    if max_width <= 0:
        return [text]
    if " " in text and not _looks_cjk(text):
        words = text.split()
        lines: list[str] = []
        current = ""
        for word in words:
            candidate = word if not current else current + " " + word
            if _text_width(font, candidate) <= max_width:
                current = candidate
                continue
            if current:
                lines.append(current)
            if _text_width(font, word) <= max_width:
                current = word
            else:
                # Keep the word whole here; the font fitter will try a smaller
                # size.  Only the final fallback splits words.
                lines.append(word)
                current = ""
        if current:
            lines.append(current)
        return _fix_kinsoku(lines, font, max_width, measured)
    # Character wrapping for CJK and unspaced text.
    lines = []
    current = ""
    for char in text:
        if char == "\n":
            lines.append(current)
            current = ""
            continue
        candidate = current + char
        if _text_width(font, candidate) <= max_width or not current:
            current = candidate
        else:
            lines.append(current)
            current = char
    if current:
        lines.append(current)
    return lines


def _split_long_word(word: str, font: ImageFont.ImageFont, max_width: int) -> list[str]:
    pieces: list[str] = []
    current = ""
    for char in word:
        if _text_width(font, current + char) <= max_width or not current:
            current += char
        else:
            pieces.append(current)
            current = char
    if current:
        pieces.append(current)
    return pieces


def _fix_kinsoku(
    lines: list[str], font: ImageFont.ImageFont, width: int, line_height: int
) -> list[str]:
    # Move prohibited leading punctuation to the previous line when it fits.
    out: list[str] = []
    for line in lines:
        if out and line and line[0] in NO_LINE_START:
            candidate = out[-1] + line[0]
            if _text_width(font, candidate) <= width * 1.08:
                out[-1] = candidate
                line = line[1:]
        while out and out[-1] and out[-1][-1] in NO_LINE_END and len(out[-1]) > 1:
            line = out[-1][-1] + line
            out[-1] = out[-1][:-1]
        if line:
            out.append(line)
    return out or [""]


def _draw_horizontal(
    draw: ImageDraw.ImageDraw,
    text: str,
    rect: Rect,
    settings: ImageSettings,
    fill: tuple[int, int, int, int],
    stroke: tuple[int, int, int, int],
    *,
    cjk: bool,
) -> None:
    padding = max(1, min(6, rect.width // 40))
    max_width = max(1, rect.width - padding * 2)
    max_height = max(1, rect.height - padding * 2)
    best: tuple[int, list[str], ImageFont.ImageFont, int] | None = None
    start = min(settings.max_font_size, max(settings.min_font_size, int(max_height * 0.95)))
    for size in range(start, settings.min_font_size - 1, -1):
        font = font_for(settings, size, cjk=cjk)
        lines = _wrap_horizontal(text, font, max_width)
        line_height = int(size * settings.line_spacing)
        total_height = line_height * len(lines)
        widest = max((_text_width(font, line) for line in lines), default=0)
        if total_height <= max_height and widest <= max_width:
            best = (size, lines, font, line_height)
            break
    if best is None:
        size = settings.min_font_size
        font = font_for(settings, size, cjk=cjk)
        best = (
            size,
            _wrap_horizontal(text, font, max_width)[
                : max(1, max_height // max(1, int(size * settings.line_spacing)))
            ],
            font,
            int(size * settings.line_spacing),
        )
    size, lines, font, line_height = best
    total_height = line_height * len(lines)
    y = rect.y + (rect.height - total_height) // 2
    stroke_width = max(0, size // 22)
    for line in lines:
        width = _text_width(font, line)
        x = rect.x + (rect.width - width) // 2
        draw.text(
            (x, y),
            line,
            font=font,
            fill=fill,
            stroke_width=stroke_width if stroke_width else 0,
            stroke_fill=stroke,
            anchor="la",
        )
        y += line_height


def _draw_vertical(
    draw: ImageDraw.ImageDraw,
    text: str,
    rect: Rect,
    settings: ImageSettings,
    fill: tuple[int, int, int, int],
    stroke: tuple[int, int, int, int],
    *,
    cjk: bool,
) -> None:
    padding = max(1, min(6, rect.width // 40))
    width = max(1, rect.width - padding * 2)
    height = max(1, rect.height - padding * 2)
    chars = [char for char in text if char not in "\n"]
    best: tuple[int, int, ImageFont.ImageFont] | None = None
    start = min(settings.max_font_size, max(settings.min_font_size, int(width * 0.9)))
    for size in range(start, settings.min_font_size - 1, -1):
        font = font_for(settings, size, cjk=cjk)
        char_step = max(1, int(size * 1.02))
        col_step = max(1, int(size * 1.08))
        per_col = max(1, height // char_step)
        cols = math.ceil(len(chars) / per_col) if chars else 1
        if cols * col_step <= width and per_col >= 1:
            best = (size, per_col, font)
            break
    if best is None:
        size = settings.min_font_size
        font = font_for(settings, size, cjk=cjk)
        best = (size, max(1, height // max(1, int(size * 1.02))), font)
    size, per_col, font = best
    cols = math.ceil(len(chars) / per_col) if chars else 1
    col_step = int(size * 1.08)
    char_step = int(size * 1.02)
    x_right = rect.right - padding
    stroke_width = max(0, size // 24)
    for index in range(cols):
        chunk = chars[index * per_col : (index + 1) * per_col]
        x = x_right - index * col_step
        y = rect.y + padding
        # Centre short columns vertically.
        if len(chunk) < per_col:
            y += (height - len(chunk) * char_step) // 2
        for char in chunk:
            width = _text_width(font, char)
            draw.text(
                (x - width, y),
                char,
                font=font,
                fill=fill,
                stroke_width=stroke_width if stroke_width else 0,
                stroke_fill=stroke,
                anchor="la",
            )
            y += char_step


def _text_width(font: ImageFont.ImageFont, text: str) -> int:
    try:
        bbox = font.getbbox(text)
    except Exception:
        return len(text) * 8
    return int(bbox[2] - bbox[0])


def _font_height(font: ImageFont.ImageFont) -> int:
    try:
        bbox = font.getbbox("Ag")
    except Exception:
        return 12
    return int(bbox[3] - bbox[1])


def _looks_cjk(text: str) -> bool:
    return bool(re.search(r"[\u3040-\u30ff\u3400-\u9fff]", text))


def _contains_cjk(text: str) -> bool:
    return _looks_cjk(text)
