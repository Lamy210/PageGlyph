"""Routing OCR engine: fast Vision for landscape pages, RapidOCR otherwise.

Apple Vision is excellent for horizontal screenshots and near-instant once
warm, but it misses vertical Japanese columns.  RapidOCR/PP-OCRv6 handles both
orientations, so PageGlyph uses Vision for landscape images and RapidOCR for
portrait/manga pages, with a fallback when Vision finds nothing.
"""

from __future__ import annotations

import logging

from PIL import Image

from pageglyph.core.lang import is_cjk_language
from pageglyph.core.types import OcrResult

from .base import OcrEngine

log = logging.getLogger(__name__)


class HybridOcrEngine(OcrEngine):
    name = "hybrid"
    #: Bump when the routing rule changes.
    routing_version = 1

    def __init__(self, *, fast: OcrEngine, robust: OcrEngine) -> None:
        self.fast = fast
        self.robust = robust

    @property
    def cache_identity(self) -> str:
        return (
            f"hybrid-v{self.routing_version}"
            f"|fast={self.fast.cache_identity}"
            f"|robust={self.robust.cache_identity}"
        )

    def _recognize(self, image: Image.Image, languages: list[str]) -> OcrResult:
        landscape = image.width > image.height * 1.05
        latin_only = all(not is_cjk_language(lang) for lang in languages)
        if (landscape or latin_only) and getattr(self.fast, "available", True):
            try:
                result = self.fast.recognize(image, languages)
                self.last_diagnostics = {
                    **getattr(self.fast, "last_diagnostics", {}),
                    "route": "fast",
                }
                if result.lines:
                    result.engine = f"{self.fast.name}+{self.robust.name}"
                    return result
            except Exception as exc:
                log.debug("fast OCR failed, using robust backend: %s", exc)
        result = self.robust.recognize(image, languages)
        self.last_diagnostics = {
            **getattr(self.robust, "last_diagnostics", {}),
            "route": "robust",
        }
        return result
