"""Property-based tests for line grouping (Phase 4 evaluation: hypothesis).

Verifies structural invariants that must hold for any valid input:
- Line conservation: every input line appears in exactly one output group
- Group count bound: groups <= input lines
- Stats consistency: stats.lines == len(input)
"""

from __future__ import annotations

import pytest

try:
    from hypothesis import given, settings
    from hypothesis import strategies as st
except ImportError:
    pytest.skip("hypothesis not installed", allow_module_level=True)

from pageglyph.core.grouping import group_lines
from pageglyph.core.types import Rect, TextLine


@st.composite
def text_lines(draw):
    """Strategy for generating valid TextLine instances."""
    text = draw(st.text(min_size=1, max_size=30, alphabet=st.characters(categories=["L", "N"])))
    x = draw(st.integers(0, 2000))
    y = draw(st.integers(0, 2000))
    width = draw(st.integers(10, 300))
    height = draw(st.integers(10, 80))
    direction = draw(st.sampled_from(["horizontal", "vertical"]))
    return TextLine(text=text, rect=Rect(x, y, width, height), direction=direction)


@settings(max_examples=200, deadline=None)
@given(st.lists(text_lines(), min_size=0, max_size=100))
def test_grouping_conserves_all_lines(lines):
    """Every input line must appear in exactly one output group."""
    groups, stats = group_lines(lines)
    assert stats.lines == len(lines)
    total_in_groups = sum(len(g.lines) for g in groups)
    assert total_in_groups == len(lines), (
        f"line conservation violated: {len(lines)} input, {total_in_groups} in groups"
    )


@settings(max_examples=200, deadline=None)
@given(st.lists(text_lines(), min_size=0, max_size=100))
def test_group_count_bounded_by_line_count(lines):
    """Number of groups cannot exceed number of input lines."""
    groups, _stats = group_lines(lines)
    assert len(groups) <= max(len(lines), 1)


@settings(max_examples=200, deadline=None)
@given(st.lists(text_lines(), min_size=1, max_size=50))
def test_no_empty_groups(lines):
    """Groups produced from non-empty input should contain at least one line."""
    groups, _ = group_lines(lines)
    for g in groups:
        assert len(g.lines) >= 1, f"empty group found: {g}"


@settings(max_examples=100, deadline=None)
@given(st.lists(text_lines(), min_size=0, max_size=100))
def test_grouping_is_deterministic(lines):
    """Same input must produce same output on repeated calls."""
    groups_a, stats_a = group_lines(lines)
    groups_b, stats_b = group_lines(lines)
    assert stats_a.lines == stats_b.lines
    assert stats_a.groups == stats_b.groups
    assert len(groups_a) == len(groups_b)
    for ga, gb in zip(groups_a, groups_b, strict=True):
        assert ga.text == gb.text
