from __future__ import annotations

from pageglyph.core.grouping import group_lines
from pageglyph.core.types import Rect, TextLine


def line(text, x, y, w, h, direction="horizontal"):
    return TextLine(text=text, rect=Rect(x, y, w, h), direction=direction)


def test_stacked_lines_merge_into_one_group():
    lines = [
        line("これは", 100, 100, 200, 30),
        line("テストです", 105, 140, 220, 30),
    ]
    groups, stats = group_lines(lines)
    assert len(groups) == 1
    assert stats.lines == 2
    assert groups[0].text == "これはテストです"


def test_separate_bubbles_stay_separate():
    lines = [
        line("left bubble", 20, 100, 120, 30),
        line("right bubble", 500, 100, 120, 30),
    ]
    groups, _ = group_lines(lines)
    assert len(groups) == 2


def test_vertical_columns_read_right_to_left():
    lines = [
        line("こんにちは", 300, 40, 40, 240, direction="vertical"),
        line("世界", 240, 40, 40, 180, direction="vertical"),
    ]
    groups, _ = group_lines(lines)
    assert len(groups) == 1
    assert groups[0].text == "こんにちは世界"
    assert groups[0].direction == "vertical"


def test_group_geometry_is_union():
    lines = [line("a", 10, 20, 100, 30), line("b", 12, 60, 120, 30)]
    groups, _ = group_lines(lines)
    assert groups[0].rect.x == 10
    assert groups[0].rect.y == 20
    assert groups[0].rect.right == 132
    assert groups[0].rect.bottom == 90


def test_empty_input():
    groups, stats = group_lines([])
    assert groups == []
    assert stats.lines == 0


def test_vertical_bubbles_do_not_merge_across_a_gap():
    # Two narrow tategaki columns 50 px apart belong to separate bubbles.
    lines = [
        line("日本語の縦書きです", 282, 88, 35, 291, direction="vertical"),
        line("右から左へ読みます", 561, 109, 37, 291, direction="vertical"),
    ]
    groups, _ = group_lines(lines)
    assert len(groups) == 2


def test_large_dense_page_stays_fast():
    import time

    lines = [line(f"t{i}", (i % 40) * 90, (i // 40) * 70, 80, 20) for i in range(2000)]
    started = time.perf_counter()
    groups, _ = group_lines(lines)
    elapsed = time.perf_counter() - started
    assert len(groups) == 200
    # A naive O(n^2) implementation takes ~4 s on this input; the spatial
    # index must keep it well under a second even on slow CI.
    assert elapsed < 2.0


def test_two_horizontal_columns_read_left_to_right():
    lines = [
        line("left top", 20, 20, 160, 30),
        line("left bottom", 20, 120, 160, 30),
        line("right top", 400, 30, 160, 30),
        line("right bottom", 400, 130, 160, 30),
    ]
    groups, _ = group_lines(lines)
    assert [group.text for group in groups] == [
        "left top",
        "left bottom",
        "right top",
        "right bottom",
    ]


def test_two_vertical_columns_read_right_to_left():
    lines = [
        line("left bubble", 100, 40, 40, 200, direction="vertical"),
        line("right bubble", 500, 240, 40, 200, direction="vertical"),
    ]
    groups, _ = group_lines(lines)
    # The right column comes first even though it starts lower on the page.
    assert [group.text for group in groups] == ["right bubble", "left bubble"]


def test_vertical_columns_with_full_width_caption_stay_right_to_left():
    lines = [
        line("left bubble", 100, 40, 40, 200, direction="vertical"),
        line("right bubble", 500, 40, 40, 200, direction="vertical"),
        # Full-width caption reaching past the right column: previously this
        # poisoned gutter detection and flipped the page to left-to-right.
        line("full width caption text", 60, 700, 640, 30),
    ]
    groups, _ = group_lines(lines)
    assert [group.text for group in groups] == [
        "right bubble",
        "left bubble",
        "full width caption text",
    ]


def test_vertical_without_gutter_falls_back_right_to_left():
    lines = [
        line("left bubble", 100, 300, 200, 100, direction="vertical"),
        line("right bubble", 250, 40, 200, 100, direction="vertical"),
    ]
    groups, _ = group_lines(lines)
    assert [group.text for group in groups] == ["right bubble", "left bubble"]


def test_vertical_bubble_does_not_merge_with_distant_caption():
    # Corpus eval-005 geometry: tall vertical columns inflate the page median
    # height, which previously merged the left column with the caption below.
    lines = [
        line("右の列です", 562, 105, 36, 389, direction="vertical"),
        line("左の列です", 280, 83, 39, 425, direction="vertical"),
        line("下の説明文です。", 95, 657, 384, 37),
    ]
    groups, _ = group_lines(lines)
    assert [group.text for group in groups] == [
        "右の列です",
        "左の列です",
        "下の説明文です。",
    ]


def test_receipt_columns_rebuild_into_rows():
    lines = [
        line("1 REAL GANACHE", 175, 551, 199, 37),
        line("16,500", 575, 545, 92, 43),
        line("EGG TART", 199, 584, 123, 39),
        line("13,000", 575, 580, 92, 40),
        line("PIZZA TOAST", 193, 614, 168, 43),
        line("16,000", 576, 614, 91, 40),
        line("TOTAL 45,500", 200, 700, 260, 40),
    ]
    groups, _ = group_lines(lines)
    texts = [group.text for group in groups]
    assert "1 REAL GANACHE 16,500" in texts
    assert "EGG TART 13,000" in texts
    assert "PIZZA TOAST 16,000" in texts
    assert texts.index("1 REAL GANACHE 16,500") < texts.index("EGG TART 13,000")


def _slanted_line(text, x, y, w, h, angle_deg):
    import math

    a = math.radians(angle_deg)
    cx, cy = 500.0, 400.0

    def rot(px, py):
        dx, dy = px - cx, py - cy
        return (
            round(cx + dx * math.cos(a) - dy * math.sin(a)),
            round(cy + dx * math.sin(a) + dy * math.cos(a)),
        )

    corners = [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
    poly = [rot(px, py) for px, py in corners]
    xs = [p[0] for p in poly]
    ys = [p[1] for p in poly]
    rect = Rect(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))
    return TextLine(text=text, rect=rect, polygon=poly)


def test_virtual_deskew_rebuilds_skewed_receipt_rows():
    # Receipt rows rotated +8 degrees (lines slope down to the right).
    lines = [
        _slanted_line("1 REAL GANACHE", 175, 551, 199, 37, 8),
        _slanted_line("16,500", 575, 545, 92, 43, 8),
        _slanted_line("EGG TART", 199, 584, 123, 39, 8),
        _slanted_line("13,000", 575, 580, 92, 40, 8),
        _slanted_line("PIZZA TOAST", 193, 614, 168, 43, 8),
        _slanted_line("16,000", 576, 614, 91, 40, 8),
    ]
    groups, _ = group_lines(lines)
    texts = [group.text for group in groups]
    assert "1 REAL GANACHE 16,500" in texts
    assert "EGG TART 13,000" in texts
    assert texts.index("1 REAL GANACHE 16,500") < texts.index("EGG TART 13,000")
    # Original geometry restored for rendering.
    restored = {line.text: line for group in groups for line in group.lines}
    assert restored["16,500"].rect.y == lines[1].rect.y
