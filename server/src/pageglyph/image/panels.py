"""Manga panel rectangle detection (OpenCV contours).

Detects large rectangular panel borders and orders them for Japanese manga
reading (rows top-to-bottom, right-to-left within a row).  Detection is
advisory: callers fall back to plain grouping when fewer than two panels
are found.
"""

from __future__ import annotations

import cv2
import numpy as np
from PIL import Image

Rect = tuple[int, int, int, int]


def detect_panels(image: Image.Image) -> list[Rect]:
    """Large rectangular panel borders, sorted in manga reading order."""
    gray = cv2.cvtColor(np.asarray(image.convert("RGB")), cv2.COLOR_RGB2GRAY)
    blur = cv2.GaussianBlur(gray, (5, 5), 0)
    edges = cv2.Canny(blur, 50, 150)
    contours, _h = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    min_area = gray.size * 0.06
    boxes: list[Rect] = []
    for contour in sorted(contours, key=cv2.contourArea, reverse=True)[:24]:
        area = cv2.contourArea(contour)
        if area < min_area:
            continue
        approx = cv2.approxPolyDP(contour, 0.02 * cv2.arcLength(contour, True), True)
        if not (4 <= len(approx) <= 10 and cv2.isContourConvex(approx)):
            continue
        x, y, w, h = cv2.boundingRect(contour)
        extent = area / max(1, w * h)
        if extent < 0.75:
            continue
        candidate: Rect = (int(x), int(y), int(w), int(h))
        # Drop near-duplicates (double borders of the same panel).
        duplicate = False
        for existing in boxes:
            ix = max(
                0,
                min(candidate[0] + candidate[2], existing[0] + existing[2])
                - max(candidate[0], existing[0]),
            )
            iy = max(
                0,
                min(candidate[1] + candidate[3], existing[1] + existing[3])
                - max(candidate[1], existing[1]),
            )
            inter = ix * iy
            union = candidate[2] * candidate[3] + existing[2] * existing[3] - inter
            if union > 0 and inter / union > 0.8:
                duplicate = True
                break
        if not duplicate:
            boxes.append(candidate)
    return order_panels_rtl(boxes)


def order_panels_rtl(panels: list[Rect]) -> list[Rect]:
    """Rows top-to-bottom; within a row, right-to-left."""
    if len(panels) < 2:
        return list(panels)
    heights = sorted(panel[3] for panel in panels)
    tolerance = max(10.0, 0.5 * heights[len(heights) // 2])
    rows: list[list[Rect]] = []
    for panel in sorted(panels, key=lambda p: p[1] + p[3] / 2):
        center_y = panel[1] + panel[3] / 2
        if rows and abs(center_y - (rows[-1][0][1] + rows[-1][0][3] / 2)) <= tolerance:
            rows[-1].append(panel)
        else:
            rows.append([panel])
    ordered: list[Rect] = []
    for row in rows:
        ordered.extend(sorted(row, key=lambda p: p[0], reverse=True))
    return ordered


def panel_index_for(rect: Rect, panels: list[Rect]) -> int | None:
    """Index of the smallest panel containing the rect center, if any."""
    cx = rect[0] + rect[2] / 2
    cy = rect[1] + rect[3] / 2
    best: tuple[int, int] | None = None
    for index, (x, y, w, h) in enumerate(panels):
        if x <= cx <= x + w and y <= cy <= y + h and (best is None or w * h < best[1]):
            best = (index, w * h)
    return best[0] if best else None
