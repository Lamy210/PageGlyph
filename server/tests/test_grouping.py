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
