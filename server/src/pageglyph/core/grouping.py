"""Group OCR lines into paragraphs / speech bubbles.

Manga bubbles are the main target.  Two lines belong together when they are
close and aligned: horizontally stacked lines share a column, and vertical
CJK columns belong to the same bubble when they sit side by side.  The
thresholds are relative to the median text size so the same code works for
thumbnails and 4K scans.
"""

from __future__ import annotations

import math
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
    lines: list[TextLine],
    *,
    max_lines_per_group: int = 12,
    panels: list[tuple[int, int, int, int]] | None = None,
) -> tuple[list[TextGroup], GroupingStats]:
    usable = [line for line in lines if line.text.strip()]
    if not usable:
        return [], GroupingStats()
    slant = _estimate_slant_degrees(usable)
    if slant is None:
        groups, stats = _group_lines_impl(usable, max_lines_per_group=max_lines_per_group)
        return _order_by_panels(groups, panels), stats
    # Virtual deskew: group in de-slanted coordinates, then restore the
    # original rects/polygons so rendering geometry is untouched.
    rotated = _rotate_lines(usable, -slant)
    groups, stats = _group_lines_impl(rotated, max_lines_per_group=max_lines_per_group)
    originals = {id(copy): original for copy, original in zip(rotated, usable, strict=True)}
    for group in groups:
        rects = []
        for line in group.lines:
            original = originals.get(id(line))
            if original is not None:
                line.rect = original.rect
                line.polygon = original.polygon
            rects.append(line.rect)
        if rects:
            merged = rects[0]
            for rect in rects[1:]:
                merged = merged.union(rect)
            group.rect = merged
        group.target_rect = None
    return _order_by_panels(groups, panels), stats


def _order_by_panels(
    groups: list[TextGroup], panels: list[tuple[int, int, int, int]] | None
) -> list[TextGroup]:
    """Stable-reorder groups into panel order and stamp ``panel_id``.

    Panels must be pre-sorted in reading order by the caller.  Each group
    is assigned to the smallest panel whose bbox contains its centroid;
    groups outside every panel keep ``panel_id = None`` and sort after
    all paneled groups.
    """
    if not panels or len(panels) < 2:
        return groups

    def panel_key(indexed: tuple[int, TextGroup]) -> tuple[int, int]:
        position, group = indexed
        cx = group.rect.x + group.rect.width / 2
        cy = group.rect.y + group.rect.height / 2
        best: tuple[int, int] | None = None
        for panel_index, (x, y, w, h) in enumerate(panels):
            if x <= cx <= x + w and y <= cy <= y + h and (best is None or w * h < best[1]):
                best = (panel_index, w * h)
        return (best[0] if best else len(panels), position)

    ordered = [group for _pos, group in sorted(enumerate(groups), key=panel_key)]
    for index, group in enumerate(ordered):
        group.id = index
        for line in group.lines:
            line.group_id = index
        # Assign panel_id based on centroid containment
        cx = group.rect.x + group.rect.width / 2
        cy = group.rect.y + group.rect.height / 2
        assigned_panel: int | None = None
        best_area: int | None = None
        for panel_index, (x, y, w, h) in enumerate(panels):
            if x <= cx <= x + w and y <= cy <= y + h:
                area = w * h
                if best_area is None or area < best_area:
                    assigned_panel = panel_index
                    best_area = area
        group.panel_id = assigned_panel
    return ordered


def _estimate_slant_degrees(lines: list[TextLine]) -> float | None:
    """Median baseline slant of horizontal lines, in degrees (image coords).

    Returns None outside the actionable 2-20 degree band.
    """
    angles: list[float] = []
    for line in lines:
        if line.direction != "horizontal" or len(line.polygon) < 2:
            continue
        (x1, y1), (x2, y2) = line.polygon[0], line.polygon[1]
        if x2 - x1 < max(20, line.rect.width * 0.5):
            continue
        angles.append(math.degrees(math.atan2(y2 - y1, x2 - x1)))
    if len(angles) < 3:
        return None
    median_angle = statistics.median(angles)
    if 2.0 <= abs(median_angle) <= 20.0:
        return median_angle
    return None


def _rotate_lines(lines: list[TextLine], degrees: float) -> list[TextLine]:
    import dataclasses

    cx = statistics.median(line.rect.x + line.rect.width / 2 for line in lines)
    cy = statistics.median(line.rect.y + line.rect.height / 2 for line in lines)
    radians = math.radians(degrees)
    cos_a, sin_a = math.cos(radians), math.sin(radians)

    def rotate_point(x: float, y: float) -> tuple[float, float]:
        dx, dy = x - cx, y - cy
        return (cx + dx * cos_a - dy * sin_a, cy + dx * sin_a + dy * cos_a)

    rotated: list[TextLine] = []
    for line in lines:
        corners = [
            (line.rect.x, line.rect.y),
            (line.rect.right, line.rect.y),
            (line.rect.right, line.rect.bottom),
            (line.rect.x, line.rect.bottom),
        ]
        points = [rotate_point(x, y) for x, y in corners]
        xs = [p[0] for p in points]
        ys = [p[1] for p in points]
        rect = Rect(
            round(min(xs)),
            round(min(ys)),
            max(1, round(max(xs) - min(xs))),
            max(1, round(max(ys) - min(ys))),
        )
        polygon = [rotate_point(x, y) for x, y in (line.polygon or corners)]
        rotated.append(dataclasses.replace(line, rect=rect, polygon=polygon))
    return rotated


def _group_lines_impl(
    lines: list[TextLine], *, max_lines_per_group: int = 12
) -> tuple[list[TextGroup], GroupingStats]:
    heights = [line.rect.height for line in lines] or [16]
    widths = [line.rect.width for line in lines] or [16]
    median_h = statistics.median(heights)
    median_w = statistics.median(widths)

    uf = _UnionFind(len(lines))
    for i, j in _candidate_pairs(lines, median_h, median_w):
        if _belongs_together(lines[i], lines[j], median_h, median_w):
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
    groups = order_groups(groups)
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


def _candidate_pairs(
    lines: list[TextLine], median_h: float, median_w: float
) -> list[tuple[int, int]]:
    """Return only index pairs that could possibly merge.

    The naive approach compares every line with every other line, which is
    O(n^2) and takes seconds on a long webtoon strip.  A pair can only merge
    when its rectangles are within the maximum gap used by
    :func:`_belongs_together`, so bucket lines into a uniform grid and compare
    neighbours.  The result is a superset of the true pairs, so grouping output
    is unchanged.
    """
    gap_x = max(1.0, 0.8 * median_h, 0.55 * median_w)
    gap_y = max(1.0, 0.55 * median_h)
    reach = math.ceil(max(gap_x, gap_y))
    cell = max(8, reach * 2)
    buckets: dict[tuple[int, int], list[int]] = {}
    for index, line in enumerate(lines):
        rect = line.rect.expand(reach)
        x1, x2 = rect.x // cell, rect.right // cell
        y1, y2 = rect.y // cell, rect.bottom // cell
        for cx in range(x1, x2 + 1):
            for cy in range(y1, y2 + 1):
                buckets.setdefault((cx, cy), []).append(index)
    seen: set[tuple[int, int]] = set()
    pairs: list[tuple[int, int]] = []
    for members in buckets.values():
        if len(members) < 2:
            continue
        for offset, left in enumerate(members):
            for right in members[offset + 1 :]:
                pair = (left, right) if left < right else (right, left)
                if pair in seen:
                    continue
                seen.add(pair)
                pairs.append(pair)
    return pairs


def order_groups(groups: list[TextGroup]) -> list[TextGroup]:
    """Order groups for reading, handling multi-column layouts.

    A plain ``(y, x)`` sort interleaves two side-by-side columns.  When there is
    a clear vertical gutter, read one column at a time: left-to-right for
    horizontal text, right-to-left for vertical CJK text.  Full-width spanning
    groups (captions/footers) are excluded from gutter detection and placed by
    vertical position.  Without a gutter, vertical pages fall back to
    right-to-left ordering instead of silently becoming left-to-right.
    """
    if len(groups) < 2:
        return list(groups)
    vertical = sum(group.direction == "vertical" for group in groups) * 2 > len(groups)
    split = _split_columns(groups)
    if split is not None:
        columns, spanning = split
        table_rows = _table_row_groups(columns)
        if table_rows is not None:
            # Receipts/tables: rebuild per-row groups, read across columns.
            result = table_rows
            for group in sorted(spanning, key=_row_order):
                position = next(
                    (i for i, other in enumerate(result) if other.rect.y > group.rect.y),
                    len(result),
                )
                result.insert(position, group)
            return result
        ordered_columns = columns if not vertical else list(reversed(columns))
        result = [group for column in ordered_columns for group in sorted(column, key=_row_order)]
        for group in sorted(spanning, key=_row_order):
            position = next(
                (i for i, other in enumerate(result) if other.rect.y > group.rect.y),
                len(result),
            )
            result.insert(position, group)
        return result
    if vertical:
        return sorted(groups, key=lambda group: (-group.rect.right, group.rect.y))
    return sorted(groups, key=_row_order)


def _row_order(group: TextGroup) -> tuple[int, int]:
    return (group.rect.y, group.rect.x)


def _table_row_groups(columns: list[list[TextGroup]]) -> list[TextGroup] | None:
    """Rebuild per-row groups when two columns form a receipt/table.

    Column grouping merges each receipt column into one tall group, losing
    row pairing.  This triggers only when both columns hold at least three
    lines, most left-column lines have a baseline-aligned partner in the
    next column, and the columns' median line widths differ strongly
    (label vs value), which excludes two-column prose and manga bubbles.
    """
    if len(columns) < 2:
        return None
    column_lines = [[line for group in column for line in group.lines] for column in columns[:2]]
    if min(len(lines) for lines in column_lines) < 3:
        return None
    widths = [statistics.median(line.rect.width for line in lines) for lines in column_lines]
    if min(widths) / max(widths) > 0.6:
        return None

    def cy(line: TextLine) -> float:
        return line.rect.y + line.rect.height / 2

    used: set[int] = set()
    pairs: list[tuple[float, list[TextLine]]] = []
    aligned = 0
    for left in column_lines[0]:
        best: TextLine | None = None
        best_id = -1
        best_diff = None
        for idx, right in enumerate(column_lines[1]):
            if idx in used:
                continue
            diff = abs(cy(left) - cy(right))
            if diff <= 0.5 * min(left.rect.height, right.rect.height) and (
                best_diff is None or diff < best_diff
            ):
                best, best_id, best_diff = right, idx, diff
        if best is not None:
            used.add(best_id)
            aligned += 1
            pairs.append((cy(left), [left, best]))
        else:
            pairs.append((cy(left), [left]))
    if aligned / len(column_lines[0]) < 0.7:
        return None
    for idx, right in enumerate(column_lines[1]):
        if idx not in used:
            pairs.append((cy(right), [right]))
    pairs.sort(key=lambda item: item[0])
    groups: list[TextGroup] = []
    for _center_y, lines in pairs:
        # Pairs are already [left-column, right-column] in reading order.
        groups.append(TextGroup.from_lines(lines, group_id=len(groups)))
    return groups


def _split_columns(
    groups: list[TextGroup],
) -> tuple[list[list[TextGroup]], list[TextGroup]] | None:
    """Split on the widest vertical gutter, if it is wide enough to be real.

    Requiring a gap of at least ~1.5% of the page width (and 10 px) keeps
    ordinary bubble spacing from being mistaken for a column boundary.
    Full-width groups (spanning >= 80% of the content width) are returned
    separately: including them would poison the cumulative-reach gutter search
    and flip vertical pages to left-to-right whenever a caption reaches the
    far column.
    """
    left = min(group.rect.x for group in groups)
    right = max(group.rect.right for group in groups)
    span = max(1, right - left)
    spanning = [group for group in groups if group.rect.width >= span * 0.8]
    spanning_ids = {id(group) for group in spanning}
    narrow = [group for group in groups if id(group) not in spanning_ids]
    if len(narrow) < 2:
        return None
    ordered = sorted(narrow, key=lambda group: group.rect.x)
    minimum = max(10, int(span * 0.015))
    reach = ordered[0].rect.right
    best_gap = 0
    best_index = 0
    for index, group in enumerate(ordered[1:], start=1):
        gap = group.rect.x - reach
        if gap > best_gap:
            best_gap = gap
            best_index = index
        reach = max(reach, group.rect.right)
    if best_gap < minimum or best_index == 0:
        return None
    return [ordered[:best_index], ordered[best_index:]], spanning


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
        # Paragraph leading up to ~2.2x font height (gap <= 1.2 * height) still
        # belongs to one block; wider gaps are separate bubbles/paragraphs.
        # Measured on the corpus: 0.55 split every document line into its own
        # group (grouping precision 0.43 on two-column pages).
        stacked = (
            vertical_gap <= median_h * 1.2
            and horizontal_overlap >= min_width * 0.25
            and abs(a.x - b.x) <= median_w * 1.5
        )
        same_line = vertical_overlap >= min_height * 0.55 and horizontal_gap <= median_h * 0.8
        return stacked or same_line

    # Mixed orientation (ruby text, sound effects): only merge on strong overlap.
    # Use the shorter line's height, not the page median: tall vertical columns
    # inflate median_h and would merge a vertical bubble with a distant caption
    # below it (corpus eval-005).
    return horizontal_overlap >= min_width * 0.5 and vertical_gap <= min_height * 0.4


def _reading_order(lines: list[TextLine]) -> list[TextLine]:
    vertical = sum(line.direction == "vertical" for line in lines) * 2 > len(lines)
    if vertical:
        # Right-to-left columns, top-to-bottom within a column.  Use the right
        # edge so this agrees with the engine-level reading-order key.
        return sorted(lines, key=lambda line: (-line.rect.right, line.rect.y))
    return sorted(lines, key=lambda line: (line.rect.y, line.rect.x))


def merge_vertical_lines(lines: list[TextLine]) -> Rect:
    rect = lines[0].rect
    for line in lines[1:]:
        rect = rect.union(line.rect)
    return rect
