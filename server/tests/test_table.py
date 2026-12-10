from __future__ import annotations

from PIL import Image, ImageDraw, ImageFont

from pageglyph.core.types import Rect, TextLine
from pageglyph.image.table import assign_lines_to_cells, detect_ruling_lines


def _font(size: int):
    try:
        return ImageFont.truetype("/System/Library/Fonts/Hiragino Sans GB.ttc", size)
    except OSError:
        return ImageFont.load_default(size=size)


def ruled_table_image() -> Image.Image:
    image = Image.new("RGB", (900, 600), "white")
    draw = ImageDraw.Draw(image)
    xs = [80, 380, 820]
    ys = [80, 220, 360, 520]
    for x in xs:
        draw.line((x, ys[0], x, ys[-1]), fill="black", width=3)
    for y in ys:
        draw.line((xs[0], y, xs[-1], y), fill="black", width=3)
    draw.text((110, 120), "項目", font=_font(30), fill="black")
    draw.text((430, 120), "金額", font=_font(30), fill="black")
    draw.text((110, 260), "りんご", font=_font(30), fill="black")
    draw.text((430, 260), "300", font=_font(30), fill="black")
    draw.text((110, 400), "みかん", font=_font(30), fill="black")
    draw.text((430, 400), "450", font=_font(30), fill="black")
    return image


def test_detect_ruling_lines_and_assign_cells():
    image = ruled_table_image()
    xs, ys = detect_ruling_lines(image)

    assert len(xs) >= 2 and len(ys) >= 3

    lines = [
        TextLine(text="項目", rect=Rect(110, 120, 80, 36)),
        TextLine(text="金額", rect=Rect(430, 120, 80, 36)),
        TextLine(text="りんご", rect=Rect(110, 260, 110, 36)),
        TextLine(text="300", rect=Rect(430, 260, 70, 36)),
        TextLine(text="みかん", rect=Rect(110, 400, 110, 36)),
        TextLine(text="450", rect=Rect(430, 400, 70, 36)),
        TextLine(text="outside", rect=Rect(10, 560, 100, 30)),
    ]
    cells = assign_lines_to_cells(lines, xs, ys)
    by_pos = {(c["row"], c["col"]): c["text"] for c in cells}

    assert by_pos[(0, 0)] == "項目"
    assert by_pos[(0, 1)] == "金額"
    assert by_pos[(1, 0)] == "りんご"
    assert by_pos[(1, 1)] == "300"
    assert by_pos[(2, 1)] == "450"
    assert all("outside" not in str(c["text"]) for c in cells)


def test_no_ruling_lines_on_plain_page():
    image = Image.new("RGB", (800, 600), "white")
    draw = ImageDraw.Draw(image)
    draw.text((100, 100), "No table here, just text.", font=_font(32), fill="black")

    xs, ys = detect_ruling_lines(image)

    assert xs == [] and ys == []
    assert assign_lines_to_cells([], xs, ys) == []
