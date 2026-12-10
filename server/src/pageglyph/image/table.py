"""Ruled-table detection and OCR-line-to-cell assignment (OpenCV).

Extracts horizontal/vertical ruling lines via morphology, clusters them into
grid coordinates, and assigns OCR lines to cells.  Borderless tables return
no grid (callers keep their existing grouping); nothing here rewrites lines.
"""

from __future__ import annotations

import cv2
import numpy as np
from PIL import Image

from pageglyph.core.types import Rect, TextLine


def _cluster_positions(values: list[int], tolerance: int = 4) -> list[int]:
    clusters: list[list[int]] = []
    for value in sorted(values):
        if clusters and value - clusters[-1][-1] <= tolerance:
            clusters[-1].append(value)
        else:
            clusters.append([value])
    return [round(sum(cluster) / len(cluster)) for cluster in clusters]


def detect_ruling_lines(image: Image.Image) -> tuple[list[int], list[int]]:
    """Return (xs, ys) of ruling-line center coordinates; empty if none."""
    gray = cv2.cvtColor(np.asarray(image.convert("RGB")), cv2.COLOR_RGB2GRAY)
    _otsu, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    height, width = gray.shape
    horizontal_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (max(15, width // 40), 1))
    vertical_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(15, height // 40)))
    horizontals = cv2.morphologyEx(binary, cv2.MORPH_OPEN, horizontal_kernel)
    verticals = cv2.morphologyEx(binary, cv2.MORPH_OPEN, vertical_kernel)

    def line_positions(mask: np.ndarray, axis: int, dimension: int) -> list[int]:
        counts = mask.sum(axis=axis) / 255.0
        # Ruling lines span a large fraction of the table; text strokes do not.
        hits = np.where(counts > 0.35 * dimension)[0].tolist()
        return _cluster_positions([int(v) for v in hits])

    ys = line_positions(horizontals, axis=1, dimension=width)
    xs = line_positions(verticals, axis=0, dimension=height)
    # A table needs at least a 2x2 grid of ruling lines.
    if len(xs) < 2 or len(ys) < 2:
        return [], []
    return xs, ys


def assign_lines_to_cells(
    lines: list[TextLine], xs: list[int], ys: list[int]
) -> list[dict[str, object]]:
    """Assign each line to the cell containing its center (when inside grid)."""
    if len(xs) < 2 or len(ys) < 2:
        return []
    cells: dict[tuple[int, int], list[TextLine]] = {}
    for line in lines:
        cx = line.rect.x + line.rect.width / 2
        cy = line.rect.y + line.rect.height / 2
        col = next((i for i in range(len(xs) - 1) if xs[i] <= cx < xs[i + 1]), None)
        row = next((i for i in range(len(ys) - 1) if ys[i] <= cy < ys[i + 1]), None)
        if col is None or row is None:
            continue
        cells.setdefault((row, col), []).append(line)
    result: list[dict[str, object]] = []
    for row, col in sorted(cells):
        cell_lines = sorted(cells[(row, col)], key=lambda line: (line.rect.y, line.rect.x))
        result.append(
            {
                "row": row,
                "col": col,
                "rect": Rect(xs[col], ys[row], xs[col + 1] - xs[col], ys[row + 1] - ys[row]),
                "text": " ".join(line.text for line in cell_lines),
                "lines": cell_lines,
            }
        )
    return result
