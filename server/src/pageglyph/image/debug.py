"""Annotated debug images for OCR / translation inspection."""

from __future__ import annotations

import io

from PIL import Image, ImageDraw, ImageFont

from pageglyph.core.types import Rect, TextGroup, TextLine


def _font(size: int) -> ImageFont.ImageFont:
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # Pillow < 10.1
        return ImageFont.load_default()


def _draw_box(
    draw: ImageDraw.ImageDraw, rect: Rect, color: tuple[int, int, int], width: int
) -> None:
    draw.rectangle(
        [rect.x, rect.y, rect.right, rect.bottom],
        outline=color,
        width=max(1, width),
    )


def annotate(
    image: Image.Image,
    lines: list[TextLine],
    groups: list[TextGroup] | None = None,
) -> bytes:
    """Draw OCR boxes (blue) and group targets (green) on a JPEG.

    This is intentionally simple: a quick visual check for missed text, bad
    boxes, and source/translation mismatches.  It never leaves the machine.
    """
    canvas = image.convert("RGB").copy()
    draw = ImageDraw.Draw(canvas)
    width = max(2, max(canvas.size) // 1200)
    for line in lines:
        _draw_box(draw, line.rect, (30, 110, 220), width)
        label = f"{line.text[:60]}"
        size = max(12, min(36, max(12, line.rect.height // 2)))
        font = _font(size)
        y = max(0, line.rect.y - size - 2)
        draw.text((line.rect.x, y), label, fill=(30, 90, 200), font=font)
    for group in groups or []:
        _draw_box(draw, group.rect, (20, 150, 90), width + 1)
        if group.target:
            size = max(12, min(34, max(12, group.rect.height // 3)))
            font = _font(size)
            draw.text(
                (group.rect.x + 2, group.rect.bottom + 2),
                group.target[:100],
                fill=(20, 120, 70),
                font=font,
            )
    buffer = io.BytesIO()
    canvas.save(buffer, format="JPEG", quality=88, optimize=True)
    return buffer.getvalue()
