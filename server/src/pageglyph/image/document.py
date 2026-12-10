"""Document quadrilateral detection, rectification and deskew (OpenCV).

Utilities for photographed documents (cards, receipts, pages).  They are
opt-in helpers: the default OCR path is unchanged, and callers should compare
OCR quality with and without rectification before enabling it automatically.
All coordinates are in the source image's pixel space and map back through
the returned homography.
"""

from __future__ import annotations

import math

import cv2
import numpy as np
from PIL import Image

Point = tuple[float, float]
Quad = tuple[Point, Point, Point, Point]


def order_quad(points: np.ndarray) -> Quad:
    """Order four points as top-left, top-right, bottom-right, bottom-left."""
    pts = np.asarray(points, dtype=np.float64).reshape(4, 2)
    sums = pts.sum(axis=1)
    diffs = np.diff(pts, axis=1).ravel()
    ordered = np.array(
        [pts[np.argmin(sums)], pts[np.argmin(diffs)], pts[np.argmax(sums)], pts[np.argmax(diffs)]]
    )
    return tuple((float(x), float(y)) for x, y in ordered)  # type: ignore[return-value]


def detect_quad(image: Image.Image) -> Quad | None:
    """Largest document-like quadrilateral, or None when none is confident."""
    quad, _method = detect_quad_detailed(image)
    return quad


def detect_quad_detailed(image: Image.Image) -> tuple[Quad | None, str]:
    """Quad plus how it was found: "approx", "hull" (low confidence) or "none".

    The hull fallback fires for any large contour (including non-documents
    like paper rolls), so callers should treat "hull" results as advisory.
    """
    rgb = np.asarray(image.convert("RGB"))
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    blur = cv2.GaussianBlur(gray, (5, 5), 0)
    edges = cv2.Canny(blur, 50, 150)
    edges = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    contours, _hierarchy = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    image_area = gray.shape[0] * gray.shape[1]
    candidates = sorted(contours, key=cv2.contourArea, reverse=True)[:5]
    for contour in candidates:
        if cv2.contourArea(contour) < 0.15 * image_area:
            continue
        for source in (contour, cv2.convexHull(contour)):
            perimeter = cv2.arcLength(source, True)
            for fraction in (0.01, 0.015, 0.02, 0.03, 0.04, 0.05):
                approx = cv2.approxPolyDP(source, fraction * perimeter, True)
                if len(approx) == 4 and cv2.isContourConvex(approx):
                    return order_quad(approx.reshape(4, 2)), "approx"
    # Fallback: extreme points of the largest contour's hull.  Always yields a
    # quad when a large contour exists; corner accuracy is lower, so callers
    # should treat it as lower-confidence than an approxPolyDP hit.
    for contour in candidates:
        if cv2.contourArea(contour) < 0.15 * image_area:
            continue
        hull = cv2.convexHull(contour).reshape(-1, 2).astype(np.float64)
        return order_quad(hull), "hull"
    return None, "none"


def quad_iou(a: Quad, b: Quad) -> float:
    """Intersection-over-union of two convex quadrilaterals."""
    pa = np.array(a, dtype=np.float32).reshape(-1, 1, 2)
    pb = np.array(b, dtype=np.float32).reshape(-1, 1, 2)
    inter_area, intersection = cv2.intersectConvexConvex(pa, pb)
    inter_area = abs(float(inter_area)) if intersection is not None and len(intersection) else 0.0
    union = abs(cv2.contourArea(pa)) + abs(cv2.contourArea(pb)) - inter_area
    return float(inter_area / union) if union > 0 else 0.0


def warp_quad(image: Image.Image, quad: Quad) -> Image.Image:
    """Rectify ``quad`` to a front-facing image."""
    width = round(
        max(
            math.dist(quad[0], quad[1]),
            math.dist(quad[3], quad[2]),
        )
    )
    height = round(
        max(
            math.dist(quad[0], quad[3]),
            math.dist(quad[1], quad[2]),
        )
    )
    width = max(1, width)
    height = max(1, height)
    source = np.array(quad, dtype=np.float32)
    destination = np.array(
        [[0, 0], [width - 1, 0], [width - 1, height - 1], [0, height - 1]], dtype=np.float32
    )
    matrix = cv2.getPerspectiveTransform(source, destination)
    warped = cv2.warpPerspective(
        np.asarray(image.convert("RGB")),
        matrix,
        (width, height),
        flags=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(255, 255, 255),
    )
    return Image.fromarray(warped)


def _rect_correction(gray: np.ndarray, foreground: np.ndarray) -> float | None:
    points = np.column_stack(np.where(foreground > 0)[::-1]).astype(np.float32)
    if len(points) < 100:
        return None
    if len(points) > 20000:
        points = points[:: len(points) // 20000 + 1]
    (_center, (w, h), angle) = cv2.minAreaRect(points)
    if min(w, h) <= 0 or max(w, h) / min(w, h) < 1.15:
        return None
    correction = angle + 90 if angle < -45 else angle
    return float(correction)


def estimate_skew(image: Image.Image) -> float:
    """Correction angle in degrees to pass to ``cv2.getRotationMatrix2D``.

    Combines a HoughLinesP double-angle mean (preferred when enough segments
    vote) with a minAreaRect fallback.  Returns 0.0 when no reliable angle is
    found or the correction would exceed 15 degrees.
    """
    rgb = np.asarray(image.convert("RGB"))
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    longest = max(gray.shape)
    if longest > 1200:
        scale = 1200 / longest
        gray = cv2.resize(
            gray,
            (max(1, round(gray.shape[1] * scale)), max(1, round(gray.shape[0] * scale))),
            interpolation=cv2.INTER_AREA,
        )
    edges = cv2.Canny(gray, 50, 150)
    segments = cv2.HoughLinesP(edges, 1, np.pi / 180, 80, minLineLength=80, maxLineGap=10)
    correction: float | None = None
    if segments is not None and len(segments) >= 10:
        weighted_sin = 0.0
        weighted_cos = 0.0
        for x1, y1, x2, y2 in segments.reshape(-1, 4):
            angle = math.degrees(math.atan2(float(y2 - y1), float(x2 - x1)))
            # Axial angles wrap at 180 degrees; fold to (-90, 90].
            angle = ((angle + 90) % 180) - 90
            if abs(angle) > 25:
                continue
            weight = math.hypot(float(x2 - x1), float(y2 - y1))
            radians = math.radians(2 * angle)
            weighted_sin += weight * math.sin(radians)
            weighted_cos += weight * math.cos(radians)
        if weighted_cos or weighted_sin:
            slope = 0.5 * math.degrees(math.atan2(weighted_sin, weighted_cos))
            # OpenCV rotation by +a changes line slope by -a, so undoing the
            # measured slope requires applying +slope.
            correction = slope
    if correction is None:
        blurred = cv2.GaussianBlur(gray, (5, 5), 0)
        _otsu, binary = cv2.threshold(blurred, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        inverted = cv2.bitwise_not(binary)
        correction = _rect_correction(gray, inverted)
    if correction is None or abs(correction) > 15:
        return 0.0
    return float(correction)


def deskew(image: Image.Image, correction: float) -> Image.Image:
    """Rotate ``image`` by ``correction`` degrees (OpenCV convention)."""
    if abs(correction) < 0.05:
        return image
    rgb = np.asarray(image.convert("RGB"))
    center = ((rgb.shape[1] - 1) / 2, (rgb.shape[0] - 1) / 2)
    matrix = cv2.getRotationMatrix2D(center, correction, 1.0)
    rotated = cv2.warpAffine(
        rgb,
        matrix,
        (rgb.shape[1], rgb.shape[0]),
        flags=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_REPLICATE,
    )
    return Image.fromarray(rotated)
