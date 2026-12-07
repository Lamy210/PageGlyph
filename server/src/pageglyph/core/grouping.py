"""Group OCR lines into paragraphs / speech bubbles.

Manga bubbles are the main target.  Two lines belong together when they are
close and aligned: horizontally stacked lines share a column, and vertical
CJK columns belong to the same bubble when they sit side by side.  The
thresholds are relative to the median text size so the same code works for
thumbnails and 4K scans.
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass

from pageglyph.core.types import Rect, TextGroup, TextLine


class _UnionFind:
    def __init__(self, size: int) -> None:
        self.parent = list(range(size))
        self.rank = [0] * size

    def find(self, item: int) -> int:
        while self.parent[item] != item:
            self.parent[item] = self.parent[self.parent[item]]
            item = self.parent[item]
        return item

    def union(self, left: int, right: int) -> None:
        root_l, root_r = self.find(left), self.find(right)
        if root_l == root_r:
            return
        if self.rank[root_l] < self.rank[root_r]:
            root_l, root_r = root_r, root_l
        self.parent[root_r] = root_l
        if self.rank[root_l] == self.rank[root_r]:
            self.rank[root_l] += 1


@dataclass
class GroupingStats:
    lines: int = 0
    groups: int = 0
    median_height: float = 0.0
    median_width: float = 0.0


def group_lines(
    lines: list[TextLine], *, max_lines_per_group: int = 12
) -> tuple[list[TextGroup], GroupingStats]:
    lines = [line for line in lines if line.text.strip()]
    if not lines:
        return [], GroupingStats()
    heights = [line.rect.height for line in lines] or [16]
    widths = [line.rect.width for line in lines] or [16]
    median_h = statistics.median(heights)
    median_w = statistics.median(widths)

    uf = _UnionFind(len(lines))
    for i, left in enumerate(lines):
        for j in range(i + 1, len(lines)):
            right = lines[j]
            if _belongs_together(left, right, median_h, median_w):
                uf.union(i, j)

    buckets: dict[int, list[TextLine]] = {}
    for index, line in enumerate(lines):
        buckets.setdefault(uf.find(index), []).append(line)
        line.group_id = uf.find(index)

    groups: list[TextGroup] = []
    for members in buckets.values():
        ordered = _reading_order(members)
        for index in range(0, len(ordered), max_lines_per_group):
            chunk = ordered[index : index + max_lines_per_group]
            group = TextGroup.from_lines(chunk, group_id=len(groups))
            group.target = ""
            groups.append(group)
    groups.sort(key=lambda group: (group.rect.y, -group.rect.right))
    for index, group in enumerate(groups):
        group.id = index
        for line in group.lines:
            line.group_id = index
    stats = GroupingStats(
        lines=len(lines),
        groups=len(groups),
        median_height=median_h,
        median_width=median_w,
    )
    return groups, stats


def _belongs_together(left: TextLine, right: TextLine, median_h: float, median_w: float) -> bool:
    a, b = left.rect, right.rect
    horizontal_gap = max(0, max(a.x, b.x) - min(a.right, b.right))
    vertical_gap = max(0, max(a.y, b.y) - min(a.bottom, b.bottom))
    vertical_overlap = max(0, min(a.bottom, b.bottom) - max(a.y, b.y))
    horizontal_overlap = max(0, min(a.right, b.right) - max(a.x, b.x))
    min_height = max(1, min(a.height, b.height))
    min_width = max(1, min(a.width, b.width))

    both_vertical = left.direction == "vertical" and right.direction == "vertical"
    both_horizontal = left.direction == "horizontal" and right.direction == "horizontal"

    if both_vertical:
        # Adjacent columns of the same bubble, or characters of one column.
        same_column = horizontal_gap <= median_w * 0.25 and vertical_overlap >= min_height * 0.2
        side_by_side = (
            horizontal_gap <= median_w * 0.55
            and vertical_overlap >= min_height * 0.45
            and min(a.width, b.width) >= median_w * 0.4
        )
        return same_column or side_by_side

    if both_horizontal:
        stacked = (
            vertical_gap <= median_h * 0.55
            and horizontal_overlap >= min_width * 0.25
            and abs(a.x - b.x) <= median_w * 1.5
        )
        same_line = vertical_overlap >= min_height * 0.55 and horizontal_gap <= median_h * 0.8
        return stacked or same_line

    # Mixed orientation (ruby text, sound effects): only merge on strong overlap.
    return horizontal_overlap >= min_width * 0.5 and vertical_gap <= median_h * 0.4


def _reading_order(lines: list[TextLine]) -> list[TextLine]:
    vertical = sum(line.direction == "vertical" for line in lines) * 2 > len(lines)
    if vertical:
        # Right-to-left columns, top-to-bottom within a column.
        return sorted(lines, key=lambda line: (-line.rect.x, line.rect.y))
    return sorted(lines, key=lambda line: (line.rect.y, line.rect.x))


def merge_vertical_lines(lines: list[TextLine]) -> Rect:
    rect = lines[0].rect
    for line in lines[1:]:
        rect = rect.union(line.rect)
    return rect
