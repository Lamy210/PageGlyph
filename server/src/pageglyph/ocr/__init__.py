"""OCR backend factory."""

from __future__ import annotations

import logging

from pageglyph.config import OcrSettings

from .base import OcrEngine

log = logging.getLogger(__name__)


def build_ocr(settings: OcrSettings) -> OcrEngine:
    provider = settings.provider.lower().strip()
    if provider == "rapidocr":
        return _rapid(settings)
    if provider == "vision":
        return _vision(settings)
    if provider == "tesseract":
        from .tesseract import TesseractEngine

        return TesseractEngine(cmd=settings.tesseract_cmd, min_score=settings.min_score)
    if provider == "hybrid":
        hybrid = _hybrid(settings)
        if hybrid is None:
            raise RuntimeError("hybrid OCR needs both RapidOCR and Apple Vision")
        return hybrid
    if provider != "auto":
        raise ValueError(f"unknown OCR provider: {settings.provider!r}")

    rapid = _rapid(settings)
    rapid.line_reocr = settings.line_reocr
    rapid.decorative_reocr = settings.decorative_reocr
    rapid.decorative_min_area = settings.decorative_min_area
    if not rapid.available:
        vision = _vision(settings)
        if vision.available:
            return vision
        tesseract = build_ocr(settings.model_copy(update={"provider": "tesseract"}))
        if tesseract.available:
            return tesseract
        raise RuntimeError(
            "No OCR backend is available. Install the 'rapidocr' and 'onnxruntime' "
            "packages, or install Tesseract 5."
        )
    return rapid


def _rapid(settings: OcrSettings) -> OcrEngine:
    from .rapidocr import RapidOcrEngine

    return RapidOcrEngine(
        det_model=settings.rapidocr_det_model,
        rec_model=settings.rapidocr_rec_model,
        lang=settings.rapidocr_lang,
        min_score=settings.min_score,
        use_coreml=settings.use_coreml,
    )


def _vision(settings: OcrSettings) -> OcrEngine:
    from .vision import VisionOcrEngine

    return VisionOcrEngine(min_score=settings.min_score)


def _hybrid(settings: OcrSettings) -> OcrEngine | None:
    rapid = _rapid(settings)
    vision = _vision(settings)
    if not rapid.available or not vision.available:
        return None
    from .hybrid import HybridOcrEngine

    hybrid = HybridOcrEngine(fast=vision, robust=rapid)
    hybrid.line_reocr = settings.line_reocr
    vision.line_reocr = settings.line_reocr
    rapid.line_reocr = settings.line_reocr
    for eng in (hybrid, vision, rapid):
        eng.decorative_reocr = settings.decorative_reocr
        eng.decorative_min_area = settings.decorative_min_area
    return hybrid
