"""Apple Vision OCR backend (macOS only).

Uses the on-device Vision framework, which is fast, private and has strong
Japanese/Latin accuracy.  It is optional; RapidOCR remains the portable
default.  Vertical CJK is handled best by RapidOCR, so the automatic backend
chooser prefers RapidOCR for vertical manga sources.
"""

from __future__ import annotations

import logging
import platform

from PIL import Image

from pageglyph.core.types import OcrResult, Rect, TextLine

from .base import OcrEngine, estimate_vertical

log = logging.getLogger(__name__)

_VISION_LANGS = {
    "ja": "ja-JP",
    "en": "en-US",
    "zh": "zh-Hans",
    "zh-Hant": "zh-Hant",
    "ko": "ko-KR",
    "fr": "fr-FR",
    "de": "de-DE",
    "es": "es-ES",
    "pt": "pt-BR",
    "it": "it-IT",
    "ru": "ru-RU",
    "uk": "uk-UA",
    "ar": "ar-SA",
    "vi": "vi-VN",
    "th": "th-TH",
}


class VisionOcrEngine(OcrEngine):
    name = "vision"

    def __init__(self, *, min_score: float = 0.3) -> None:
        self.min_score = min_score
        # Vision ships with the OS, so the OS version is the model revision.
        self._cache_identity = f"vision|{platform.mac_ver()[0] or platform.platform()}"
        self.last_diagnostics: dict = {}

    @property
    def cache_identity(self) -> str:
        return self._cache_identity

    @property
    def available(self) -> bool:
        try:
            import Vision  # noqa: F401
        except Exception:
            return False
        return True

    def _recognize(self, image: Image.Image, languages: list[str]) -> OcrResult:
        import io

        import Vision
        from Foundation import NSData

        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        data = buffer.getvalue()
        request = Vision.VNRecognizeTextRequest.alloc().init()
        request.setRecognitionLevel_(Vision.VNRequestTextRecognitionLevelAccurate)
        request.setUsesLanguageCorrection_(True)
        if languages:
            codes = [_VISION_LANGS.get(lang, lang) for lang in languages]
            request.setRecognitionLanguages_(codes)
        handler = Vision.VNImageRequestHandler.alloc().initWithData_options_(
            NSData.dataWithBytes_length_(data, len(data)), None
        )
        ok, error = handler.performRequests_error_([request], None)
        if not ok:
            raise RuntimeError(f"Vision OCR failed: {error}")

        width, height = image.size
        lines: list[TextLine] = []
        decorative_candidates: list[tuple[Rect, float]] = []
        observations = list(request.results() or [])
        dropped_empty = 0
        dropped_low_score = 0
        max_score = 0.0
        for observation in observations:
            candidates = observation.topCandidates_(1)
            if not candidates:
                dropped_empty += 1
                continue
            candidate = candidates[0]
            text = str(candidate.string()).strip()
            score = float(candidate.confidence())
            max_score = max(max_score, score)
            if not text:
                dropped_empty += 1
                continue
            if score < self.min_score:
                dropped_low_score += 1
                # Stash large sub-threshold observations as decorative
                # candidates so the base class can retry with upscaled crops.
                if getattr(self, "decorative_reocr", False):
                    bbox = observation.boundingBox()
                    rx = float(bbox.origin.x) * width
                    ry = (1.0 - float(bbox.origin.y) - float(bbox.size.height)) * height
                    rw = float(bbox.size.width) * width
                    rh = float(bbox.size.height) * height
                    rect = Rect(round(rx), round(ry), max(1, round(rw)), max(1, round(rh)))
                    if rect.area >= getattr(self, "decorative_min_area", 400):
                        decorative_candidates.append((rect, score))
                continue
            bbox = observation.boundingBox()
            x = float(bbox.origin.x) * width
            y = (1.0 - float(bbox.origin.y) - float(bbox.size.height)) * height
            w = float(bbox.size.width) * width
            h = float(bbox.size.height) * height
            rect = Rect(round(x), round(y), max(1, round(w)), max(1, round(h)))
            direction = "vertical" if estimate_vertical(text, rect) else "horizontal"
            lines.append(
                TextLine(
                    text=text,
                    rect=rect,
                    polygon=[
                        (rect.x, rect.y),
                        (rect.right, rect.y),
                        (rect.right, rect.bottom),
                        (rect.x, rect.bottom),
                    ],
                    score=score,
                    direction=direction,
                )
            )
        self.last_diagnostics = {
            "engine": self.name,
            "raw_boxes": len(observations),
            "kept": len(lines),
            "dropped_empty": dropped_empty,
            "dropped_low_score": dropped_low_score,
            "max_score": round(max_score, 4),
            "min_score": self.min_score,
        }
        ocr_result = OcrResult(lines=lines, engine=self.name)
        if decorative_candidates:
            ocr_result._decorative_candidates = decorative_candidates  # type: ignore[attr-defined]
        return ocr_result
