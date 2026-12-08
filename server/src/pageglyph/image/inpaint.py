"""Text removal (OpenCV inpainting plus flat-background fill)."""

from __future__ import annotations

import logging
import statistics

import cv2
import numpy as np

from pageglyph.config import ImageSettings
from pageglyph.core.types import TextGroup, TextLine

log = logging.getLogger(__name__)


def adaptive_dilation(lines: list[TextLine], settings: ImageSettings) -> int:
    """Mask dilation scaled to the local glyph height.

    A fixed radius leaves halos around large text and eats fine line art next
    to small text.  Grown from the median line height but never below the
    configured base, and capped at 3x the base so a giant title cannot erase a
    whole panel.
    """
    base = max(0, settings.mask_dilation)
    heights = sorted(line.rect.height for line in lines if line.rect.height > 0)
    if base == 0 or settings.mask_dilation_ratio <= 0 or not heights:
        return base
    target = round(statistics.median(heights) * settings.mask_dilation_ratio)
    cap = max(base, min(15, base * 3))
    return max(base, min(cap, target))


def build_mask(
    shape: tuple[int, int],
    lines: list[TextLine],
    dilation: int = 3,
    *,
    image: np.ndarray | None = None,
) -> np.ndarray:
    height, width = shape
    mask = np.zeros((height, width), dtype=np.uint8)
    for line in lines:
        rect = line.rect
        x1, y1 = max(0, rect.x), max(0, rect.y)
        x2, y2 = min(width, rect.right), min(height, rect.bottom)
        if x2 <= x1 or y2 <= y1:
            continue
        if image is not None:
            # Only erase pixels that actually differ from the local background
            # (antialiased glyph pixels), not the whole OCR box.  This keeps
            # the mask from spilling past a speech-bubble border.
            region = image[y1:y2, x1:x2].astype(np.int16)
            median = np.median(region.reshape(-1, 3), axis=0).astype(np.int16)
            distance = np.max(np.abs(region - median), axis=2)
            local = (distance > 55).astype(np.uint8) * 255
            if local.any():
                mask[y1:y2, x1:x2] = np.maximum(mask[y1:y2, x1:x2], local)
                continue
        if line.polygon:
            points = np.array([[int(x), int(y)] for x, y in line.polygon], dtype=np.int32)
            cv2.fillPoly(mask, [points], 255)
        else:
            cv2.rectangle(mask, (x1, y1), (x2 - 1, y2 - 1), 255, thickness=-1)
    if dilation > 0:
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (dilation * 2 + 1, dilation * 2 + 1))
        mask = cv2.dilate(mask, kernel, iterations=1)
    return mask


def remove_text(image: np.ndarray, groups: list[TextGroup], settings: ImageSettings) -> np.ndarray:
    if settings.text_removal == "none" or not groups:
        return image.copy()
    lines = [line for group in groups for line in group.lines]
    mask = build_mask(image.shape[:2], lines, adaptive_dilation(lines, settings), image=image)
    if not mask.any():
        return image.copy()

    result = image.copy()
    if settings.background in {"white", "black"}:
        color = (255, 255, 255) if settings.background == "white" else (0, 0, 0)
        result[mask > 0] = color
        return result
    if settings.background == "auto":
        for group in groups:
            _fill_flat_region(result, mask, group)
    method = cv2.INPAINT_TELEA if settings.inpaint_method == "telea" else cv2.INPAINT_NS
    # ``_fill_flat_region`` clears pixels it already filled, so only textured
    # or edge areas remain to be inpainted.
    if mask.any():
        result = cv2.inpaint(result, mask, settings.inpaint_radius, method)
    return result


def _fill_flat_region(result: np.ndarray, mask: np.ndarray, group: TextGroup) -> None:
    """Fill a uniform background (speech bubble) with its dominant colour.

    Filling the whole text rectangle (rather than per-pixel inpainting) removes
    the source text cleanly and avoids ghost glyphs.  The rectangle is inset a
    little so a bubble outline just outside the OCR box is preserved.  Groups
    over artwork fail the uniformity test and fall through to inpainting.
    """
    height, width = mask.shape
    rect = group.rect
    inset = max(1, min(4, rect.height // 12))
    x1, y1 = max(0, rect.x + inset), max(0, rect.y + inset)
    x2, y2 = min(width, rect.right - inset), min(height, rect.bottom - inset)
    if x2 - x1 < 3 or y2 - y1 < 3:
        return
    region = result[y1:y2, x1:x2]
    inner = mask[y1:y2, x1:x2] > 0
    if inner.sum() == 0:
        return
    # Ring = pixels just outside the text rectangle, still inside the group.
    ring_rect = rect.expand(max(3, rect.height // 8))
    rx1, ry1 = max(0, ring_rect.x), max(0, ring_rect.y)
    rx2, ry2 = min(width, ring_rect.right), min(height, ring_rect.bottom)
    ring_region = result[ry1:ry2, rx1:rx2]
    ring_mask = mask[ry1:ry2, rx1:rx2] > 0
    ring = ring_region[~ring_mask]
    if ring.size == 0:
        return
    median = np.median(ring.reshape(-1, 3), axis=0)
    deviation = float(
        np.mean(np.abs(ring.reshape(-1, 3).astype(np.int16) - median.astype(np.int16)))
    )
    if deviation > 18.0:
        return
    # Fill only bubble-background and glyph pixels; pixels from a different
    # background (the panel behind a bubble edge) are left untouched.
    background = median.astype(np.int16)
    distance = np.max(np.abs(region.astype(np.int16) - background), axis=2)
    fill = (distance < 15) | (distance > 85)
    region[fill] = median.astype(np.uint8)
    submask = mask[y1:y2, x1:x2]
    submask[fill] = 0


def solid_color_for(image: np.ndarray, group: TextGroup) -> tuple[int, int, int]:
    """Return the dominant background colour around a group."""
    height, width = image.shape[:2]
    rect = group.rect.expand(max(3, group.rect.height // 6))
    x1, y1 = max(0, rect.x), max(0, rect.y)
    x2, y2 = min(width, rect.right), min(height, rect.bottom)
    if x2 <= x1 or y2 <= y1:
        return (255, 255, 255)
    region = image[y1:y2, x1:x2].reshape(-1, 3)
    median = np.median(region, axis=0)
    return int(median[0]), int(median[1]), int(median[2])
