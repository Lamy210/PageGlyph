"""Per-bubble image restoration for manga translation.

Evaluates and integrates inpainting models:
- LaMa (Large Mask inpainting): High-quality, general purpose
- MI-GAN: Manga-specific inpainting
- OpenCV Telea/NS: Fast fallback (already in image/inpaint.py)

P0 scope: Integration harness with OpenCV fallback. LaMa/MI-GAN
evaluation and integration based on quality benchmarks.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

import numpy as np

from pageglyph.config import ImageSettings
from pageglyph.core.types import TextGroup
from pageglyph.image.inpaint import remove_text
from pageglyph.manga.bubbles import BubbleRegion

log = logging.getLogger(__name__)


class RestoreBackend(StrEnum):
    """Available image restoration backends."""

    OPENCV = "opencv"
    LAMA = "lama"
    MI_GAN = "mi-gan"


@dataclass
class RestoreResult:
    """Result of restoring a single bubble region."""

    image: np.ndarray
    backend: str
    elapsed_ms: float = 0.0
    quality_score: float = 0.0
    metadata: dict[str, Any] | None = None


class BubbleRestorer:
    """Per-bubble image restoration with backend evaluation.

    P0 uses OpenCV inpainting as baseline. LaMa and MI-GAN are
    evaluated for quality improvement on manga-specific content.
    """

    def __init__(
        self,
        backend: RestoreBackend | str = RestoreBackend.OPENCV,
        settings: ImageSettings | None = None,
    ) -> None:
        self.backend = backend if isinstance(backend, RestoreBackend) else RestoreBackend(backend)
        self.settings = settings or ImageSettings()
        self._lama_model: Any = None
        self._migan_model: Any = None

    @property
    def available(self) -> bool:
        """Check if the configured backend is available."""
        if self.backend == RestoreBackend.OPENCV:
            return True
        if self.backend == RestoreBackend.LAMA:
            return self._lama_model is not None
        if self.backend == RestoreBackend.MI_GAN:
            return self._migan_model is not None
        return False

    def restore_bubble(
        self,
        image: np.ndarray,
        bubble: BubbleRegion,
        groups: list[TextGroup] | None = None,
    ) -> RestoreResult:
        """Restore a single bubble region by removing text and inpainting.

        Args:
            image: Source image as numpy array (RGB).
            bubble: Detected bubble region to restore.
            groups: Text groups within this bubble for precise masking.

        Returns:
            Restored image region with metadata.
        """
        import time

        started = time.perf_counter()

        # Extract bubble region with padding
        rect = bubble.rect
        h, w = image.shape[:2]
        pad = max(4, min(rect.height, rect.width) // 8)
        x1 = max(0, rect.x - pad)
        y1 = max(0, rect.y - pad)
        x2 = min(w, rect.right + pad)
        y2 = min(h, rect.bottom + pad)

        region = image[y1:y2, x1:x2].copy()

        if self.backend == RestoreBackend.OPENCV:
            restored = self._restore_opencv(region, groups, bubble)
        elif self.backend == RestoreBackend.LAMA and self._lama_model is not None:
            restored = self._restore_lama(region, groups, bubble)
        elif self.backend == RestoreBackend.MI_GAN and self._migan_model is not None:
            restored = self._restore_migan(region, groups, bubble)
        else:
            # Fallback to OpenCV
            if self.backend != RestoreBackend.OPENCV:
                log.warning(
                    "Backend %s unavailable, falling back to OpenCV",
                    self.backend.value,
                )
            restored = self._restore_opencv(region, groups, bubble)

        elapsed = (time.perf_counter() - started) * 1000

        # Place restored region back
        result_image = image.copy()
        result_image[y1:y2, x1:x2] = restored

        return RestoreResult(
            image=result_image,
            backend=self.backend.value,
            elapsed_ms=elapsed,
            quality_score=self._estimate_quality(restored, region),
        )

    def restore_page(
        self,
        image: np.ndarray,
        bubbles: list[BubbleRegion],
        groups: list[TextGroup],
    ) -> np.ndarray:
        """Restore all bubbles on a page.

        Processes bubbles in order, accumulating restorations.
        """
        result = image.copy()

        for bubble in bubbles:
            # Find groups within this bubble
            bubble_groups = [g for g in groups if self._group_in_bubble(g, bubble)]

            restoration = self.restore_bubble(result, bubble, bubble_groups)
            result = restoration.image

        return result

    def _restore_opencv(
        self,
        region: np.ndarray,
        groups: list[TextGroup] | None,
        bubble: BubbleRegion,
    ) -> np.ndarray:
        """OpenCV-based restoration using existing inpaint module."""
        if not groups:
            return region.copy()

        # Use existing remove_text which handles glyph masking and flat fill
        return remove_text(region, groups, self.settings)

    def _restore_lama(
        self,
        region: np.ndarray,
        groups: list[TextGroup] | None,
        bubble: BubbleRegion,
    ) -> np.ndarray:
        """LaMa model restoration (placeholder for P0 evaluation)."""
        # TODO: Integrate LaMa model after P0 evaluation
        # LaMa excels at large mask regions and texture synthesis
        raise NotImplementedError("LaMa integration pending P0 evaluation")

    def _restore_migan(
        self,
        region: np.ndarray,
        groups: list[TextGroup] | None,
        bubble: BubbleRegion,
    ) -> np.ndarray:
        """MI-GAN model restoration (placeholder for P0 evaluation)."""
        # TODO: Integrate MI-GAN model after P0 evaluation
        # MI-GAN is optimized for manga-style line art and screentone
        raise NotImplementedError("MI-GAN integration pending P0 evaluation")

    def _group_in_bubble(self, group: TextGroup, bubble: BubbleRegion) -> bool:
        """Check if a text group falls within a bubble region."""
        gr = group.rect
        br = bubble.rect
        # Check center point
        cx = gr.x + gr.width // 2
        cy = gr.y + gr.height // 2
        return br.x <= cx <= br.right and br.y <= cy <= br.bottom

    def _estimate_quality(self, restored: np.ndarray, original: np.ndarray) -> float:
        """Simple quality estimation for restored region.

        P0 uses basic metrics. Full perceptual quality assessment in P1.
        """
        if restored.shape != original.shape:
            return 0.0

        # Lower difference = better preservation of non-text areas
        diff = np.abs(restored.astype(float) - original.astype(float)).mean()
        # Normalize to 0-1 range (lower diff = higher quality)
        quality = max(0.0, 1.0 - diff / 128.0)
        return round(quality, 3)

    def evaluate_backends(
        self,
        image: np.ndarray,
        bubble: BubbleRegion,
        groups: list[TextGroup],
    ) -> dict[str, Any]:
        """Compare restoration quality across available backends."""
        results: dict[str, Any] = {}

        # Always test OpenCV
        opencv_result = self._restore_opencv(image.copy(), groups, bubble)
        results["opencv"] = {
            "quality": self._estimate_quality(opencv_result, image),
            "available": True,
        }

        # Test LaMa if available
        if self._lama_model is not None:
            try:
                lama_result = self._restore_lama(image.copy(), groups, bubble)
                results["lama"] = {
                    "quality": self._estimate_quality(lama_result, image),
                    "available": True,
                }
            except Exception as e:
                results["lama"] = {"error": str(e), "available": False}
        else:
            results["lama"] = {"available": False, "note": "Not integrated (P0)"}

        # Test MI-GAN if available
        if self._migan_model is not None:
            try:
                migan_result = self._restore_migan(image.copy(), groups, bubble)
                results["mi-gan"] = {
                    "quality": self._estimate_quality(migan_result, image),
                    "available": True,
                }
            except Exception as e:
                results["mi-gan"] = {"error": str(e), "available": False}
        else:
            results["mi-gan"] = {"available": False, "note": "Not integrated (P0)"}

        return results
