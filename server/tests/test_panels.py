from __future__ import annotations

from PIL import Image, ImageDraw

from pageglyph.core.grouping import group_lines
from pageglyph.core.types import Rect, TextLine
from pageglyph.image.panels import detect_panels


def test_detect_panels_finds_grid():
    image = Image.new("RGB", (1000, 800), "white")
    draw = ImageDraw.Draw(image)
    for box in [(40, 40, 460, 340), (520, 40, 960, 340), (40, 400, 460, 760), (520, 400, 960, 760)]:
        draw.rectangle(box, outline="black", width=5)

    panels = detect_panels(image)

    assert len(panels) >= 4
    # RTL row order: top-right panel first.
    assert panels[0][0] > 480


def test_panel_ordering_reorders_groups_rtl():
    panels = [(520, 40, 440, 300), (40, 40, 420, 300), (520, 400, 440, 360), (40, 400, 420, 360)]
    lines = [
        TextLine(text="top-left", rect=Rect(80, 100, 200, 40)),
        TextLine(text="top-right", rect=Rect(600, 100, 200, 40)),
        TextLine(text="bottom-left", rect=Rect(80, 500, 200, 40)),
        TextLine(text="bottom-right", rect=Rect(600, 500, 200, 40)),
    ]

    groups, _ = group_lines(lines, panels=panels)

    assert [group.text for group in groups] == [
        "top-right",
        "top-left",
        "bottom-right",
        "bottom-left",
    ]


def test_no_panels_keeps_existing_order():
    lines = [
        TextLine(text="first", rect=Rect(80, 100, 200, 40)),
        TextLine(text="second", rect=Rect(600, 100, 200, 40)),
    ]
    groups, _ = group_lines(lines)
    assert [group.text for group in groups] == ["first", "second"]
