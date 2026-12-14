"""Speech bubble detection for manga pages.

Evaluates multiple OSS backends (KOMA, manga-image-translator, PaddleOCR-VL)
and provides a unified interface. Falls back to OpenCV contour detection when
specialized models are unavailable.

P0 scope: Integration harness + OpenCV fallback. Model-specific adapters are
stubbed for evaluation in P0 and full integration in P1.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

import cv2
import numpy as np
from PIL import Image

from pageglyph.core.types import Rect

log = logging.getLogger(__name__)


class BubbleKind(StrEnum):
    """Classification of bubble region types."""

    SPEECH = "speech"
    THOUGHT = "thought"
    SOUND_EFFECT = "sound_effect"
    NARRATION = "narration"
    UNKNOWN = "unknown"


@dataclass
class BubbleRegion:
    """A detected speech/text region in a manga page."""

    rect: Rect
    kind: BubbleKind = BubbleKind.UNKNOWN
    confidence: float = 0.0
    polygon: list[tuple[float, float]] = field(default_factory=list)
    #: Index of the panel this bubble belongs to, if detected.
    panel_index: int | None = None
    #: Raw backend-specific metadata.
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def area(self) -> int:
        return self.rect.area

    def to_dict(self) -> dict[str, Any]:
        return {
            "geometry": self.rect.to_dict(),
            "kind": self.kind.value,
            "confidence": round(self.confidence, 3),
            "panelIndex": self.panel_index,
            "polygon": [[x, y] for x, y in self.polygon],
        }


class BubbleBackend(StrEnum):
    """Available bubble detection backends."""

    OPENCV = "opencv"
    KOMA = "koma"
    MANGA_IMAGE_TRANSLATOR = "manga-image-translator"
    PADDLEOCR_VL = "paddleocr-vl"


class BubbleDetector:
    """Unified bubble detection across multiple backends.

    P0 implementation uses OpenCV contour-based detection as the baseline.
    Other backends are evaluated and integrated based on accuracy benchmarks.
    """

    def __init__(
        self,
        backend: BubbleBackend | str = BubbleBackend.OPENCV,
        *,
        min_area_ratio: float = 0.002,
        max_area_ratio: float = 0.15,
        aspect_range: tuple[float, float] = (0.3, 3.0),
    ) -> None:
        self.backend = backend if isinstance(backend, BubbleBackend) else BubbleBackend(backend)
        self.min_area_ratio = min_area_ratio
        self.max_area_ratio = max_area_ratio
        self.aspect_range = aspect_range
        self._backend_instance: Any = None

    @property
    def available(self) -> bool:
        """Check if the configured backend is available."""
        if self.backend == BubbleBackend.OPENCV:
            return True
        # P0: Other backends require evaluation; report unavailable until integrated
        log.info("Bubble backend %s not yet integrated (P0 evaluation phase)", self.backend.value)
        return False

    def detect(
        self,
        image: Image.Image,
        *,
        panels: list[tuple[int, int, int, int]] | None = None,
    ) -> list[BubbleRegion]:
        """Detect speech bubbles and text regions in a manga page.

        Args:
            image: Input manga page image.
            panels: Optional pre-detected panel rectangles (x, y, w, h).

        Returns:
            List of detected bubble regions sorted by reading order.
        """
        if self.backend == BubbleBackend.OPENCV:
            return self._detect_opencv(image, panels)

        # Fallback to OpenCV if preferred backend unavailable
        if not self.available:
            log.warning("Backend %s unavailable, falling back to OpenCV", self.backend.value)
            return self._detect_opencv(image, panels)

        raise NotImplementedError(f"Backend {self.backend.value} integration pending")

    def _detect_opencv(
        self,
        image: Image.Image,
        panels: list[tuple[int, int, int, int]] | None,
    ) -> list[BubbleRegion]:
        """OpenCV contour-based bubble detection.

        Detects elliptical/rectangular white regions typical of speech bubbles.
        Uses adaptive thresholding and contour analysis.
        """
        img_array = np.asarray(image.convert("RGB"))
        gray = cv2.cvtColor(img_array, cv2.COLOR_RGB2GRAY)
        height, width = gray.shape
        total_area = height * width

        # Adaptive threshold to find white bubble regions
        blur = cv2.GaussianBlur(gray, (7, 7), 0)
        _, binary = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)

        # Find contours
        contours, _hierarchy = cv2.findContours(binary, cv2.RETR_TREE, cv2.CHAIN_APPROX_SIMPLE)

        bubbles: list[BubbleRegion] = []
        min_area = total_area * self.min_area_ratio
        max_area = total_area * self.max_area_ratio

        for _i, contour in enumerate(contours):
            area = cv2.contourArea(contour)
            if area < min_area or area > max_area:
                continue

            x, y, w, h = cv2.boundingRect(contour)
            aspect = w / max(1, h)
            if not (self.aspect_range[0] <= aspect <= self.aspect_range[1]):
                continue

            # Check if region is predominantly white (bubble interior)
            roi = gray[y : y + h, x : x + w]
            mean_val = np.mean(roi)
            if mean_val < 180:  # Not white enough to be a bubble
                continue

            # Approximate shape for polygon
            epsilon = 0.02 * cv2.arcLength(contour, True)
            approx = cv2.approxPolyDP(contour, epsilon, True)
            polygon = [(float(pt[0][0]), float(pt[0][1])) for pt in approx]

            # Classify bubble type heuristically
            kind = self._classify_bubble_shape(w, h, approx, mean_val)

            # Determine panel membership
            panel_idx = None
            if panels:
                cx, cy = x + w // 2, y + h // 2
                for pi, (px, py, pw, ph) in enumerate(panels):
                    if px <= cx <= px + pw and py <= cy <= py + ph:
                        panel_idx = pi
                        break

            rect = Rect(x, y, w, h)
            confidence = min(1.0, area / (w * h)) * (mean_val / 255.0)

            bubbles.append(
                BubbleRegion(
                    rect=rect,
                    kind=kind,
                    confidence=confidence,
                    polygon=polygon,
                    panel_index=panel_idx,
                    metadata={"mean_brightness": float(mean_val), "contour_area": float(area)},
                )
            )

        # Sort by manga reading order (top-to-bottom, right-to-left within rows)
        bubbles = self._sort_reading_order(bubbles, width, height)

        log.debug("Detected %d bubbles via OpenCV", len(bubbles))
        return bubbles

    def _classify_bubble_shape(
        self,
        w: int,
        h: int,
        approx: np.ndarray,
        mean_brightness: float,
    ) -> BubbleKind:
        """Heuristic classification of bubble type from shape."""
        num_vertices = len(approx)
        aspect = w / max(1, h)

        # Thought bubbles: cloud-like, many vertices, roughly circular
        if num_vertices > 8 and 0.7 <= aspect <= 1.4:
            return BubbleKind.THOUGHT

        # Narration boxes: rectangular, often at edges
        if num_vertices <= 5 and aspect > 1.5:
            return BubbleKind.NARRATION

        # Sound effects: irregular, often outside panels
        if num_vertices > 6 and aspect > 1.3:
            return BubbleKind.SOUND_EFFECT

        # Default to speech
        return BubbleKind.SPEECH

    def _sort_reading_order(
        self,
        bubbles: list[BubbleRegion],
        width: int,
        height: int,
    ) -> list[BubbleRegion]:
        """Sort bubbles in Japanese manga reading order."""
        if not bubbles:
            return []

        # Group into rows by vertical position
        tolerance = height * 0.05
        rows: list[list[BubbleRegion]] = []
        for bubble in sorted(bubbles, key=lambda b: b.rect.y):
            placed = False
            for row in rows:
                if abs(bubble.rect.y - row[0].rect.y) <= tolerance:
                    row.append(bubble)
                    placed = True
                    break
            if not placed:
                rows.append([bubble])

        # Within each row, sort right-to-left
        ordered: list[BubbleRegion] = []
        for row in rows:
            row.sort(key=lambda b: b.rect.x, reverse=True)
            ordered.extend(row)

        return ordered

    def evaluate_backends(
        self,
        image: Image.Image,
        ground_truth: list[BubbleRegion] | None = None,
    ) -> dict[str, Any]:
        """Evaluate all available backends against each other or ground truth.

        Returns comparison metrics for backend selection.
        """
        results: dict[str, Any] = {}

        # Always run OpenCV as baseline
        opencv_results = self._detect_opencv(image, None)
        results["opencv"] = {
            "count": len(opencv_results),
            "regions": [r.to_dict() for r in opencv_results],
        }

        # TODO: Add KOMA, manga-image-translator, PaddleOCR-VL evaluations
        # These will be implemented after P0 benchmarking

        return results
