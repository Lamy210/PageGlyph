"""RapidOCR (PP-OCRv6 via ONNX Runtime) backend.

RapidOCR is Apache-2.0, runs on CPU with no external service, and its default
model handles Japanese, Chinese, Korean and Latin text, including vertical
columns.  It is the default backend because it works identically on macOS and
Linux.
"""

from __future__ import annotations

import hashlib
import logging
import threading
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as package_version
from pathlib import Path
from typing import Any

from PIL import Image

from pageglyph.core.types import OcrResult, Rect, TextLine

from .base import OcrEngine, estimate_vertical

log = logging.getLogger(__name__)


class RapidOcrEngine(OcrEngine):
    name = "rapidocr"

    def __init__(
        self,
        *,
        det_model: str = "",
        rec_model: str = "",
        lang: str = "ch",
        min_score: float = 0.3,
        use_coreml: bool = False,
    ) -> None:
        self.det_model = det_model
        self.rec_model = rec_model
        self.lang = lang
        self.min_score = min_score
        self.use_coreml = use_coreml
        self._engine: Any = None
        self._lock = threading.Lock()
        self._cache_identity: str | None = None

    @property
    def cache_identity(self) -> str:
        """RapidOCR package revision, language and any custom weight digests.
        The bundled/default weights are versioned with the package, so the
        package version and ``lang`` identify them.  Explicit model paths are
        hashed so replacing a file is a cache miss even at the same version.
        """
        if self._cache_identity is None:
            try:
                package = package_version("rapidocr")
            except PackageNotFoundError:  # pragma: no cover - installed in prod
                package = "unknown"
            parts = [f"rapidocr|{package}|lang={self.lang}"]
            if self.det_model:
                parts.append(f"det={_file_digest(self.det_model)}")
            if self.rec_model:
                parts.append(f"rec={_file_digest(self.rec_model)}")
            if self.use_coreml:
                parts.append("coreml=1")
            self._cache_identity = "|".join(parts)
        return self._cache_identity

    def _get_engine(self) -> Any:
        if self._engine is not None:
            return self._engine
        with self._lock:
            if self._engine is not None:
                return self._engine
            from rapidocr import RapidOCR

            params: dict[str, Any] = {}
            if self.det_model:
                params["Det.model_path"] = self.det_model
            if self.rec_model:
                params["Rec.model_path"] = self.rec_model
            if self.lang and self.lang != "ch":
                params["Rec.lang_type"] = self.lang
            if self.use_coreml:
                params["EngineConfig.onnxruntime.use_coreml"] = True
            self._engine = RapidOCR(params=params) if params else RapidOCR()
            return self._engine

    def _recognize(self, image: Image.Image, languages: list[str]) -> OcrResult:
        import numpy as np

        engine = self._get_engine()
        result = engine(np.asarray(image))
        boxes = getattr(result, "boxes", None)
        texts = getattr(result, "txts", None) or ()
        scores = getattr(result, "scores", None) or ()
        lines: list[TextLine] = []
        decorative_candidates: list[tuple[Rect, float]] = []
        raw_count = len(boxes) if boxes is not None else 0
        dropped_empty = 0
        dropped_low_score = 0
        max_score = 0.0
        if boxes is not None:
            for index, box in enumerate(boxes):
                try:
                    text = str(texts[index]) if index < len(texts) else ""
                    score = float(scores[index]) if index < len(scores) else 0.0
                except (IndexError, TypeError):
                    continue
                max_score = max(max_score, score)
                if not text.strip():
                    dropped_empty += 1
                    continue
                if score < self.min_score:
                    dropped_low_score += 1
                    # Stash large sub-threshold boxes as decorative candidates
                    # so the base class can retry them with upscaled crops.
                    if getattr(self, "decorative_reocr", False):
                        points = [(float(p[0]), float(p[1])) for p in box]
                        rect = Rect.from_polygon(points)
                        if rect.area >= getattr(self, "decorative_min_area", 400):
                            decorative_candidates.append((rect, score))
                    continue
                points = [(float(p[0]), float(p[1])) for p in box]
                rect = Rect.from_polygon(points)
                direction = "vertical" if estimate_vertical(text, rect) else "horizontal"
                lines.append(
                    TextLine(
                        text=text.strip(),
                        rect=rect,
                        polygon=points,
                        score=score,
                        direction=direction,
                    )
                )
        self.last_diagnostics = {
            "engine": self.name,
            "raw_boxes": raw_count,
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

    @property
    def available(self) -> bool:
        try:
            import onnxruntime  # noqa: F401
            import rapidocr  # noqa: F401
        except Exception:  # pragma: no cover - depends on optional install
            return False
        return True


def _file_digest(path: str) -> str:
    """Content digest of an explicit model file; falls back to its name."""
    model = Path(path)
    try:
        hasher = hashlib.sha256()
        with model.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                hasher.update(chunk)
        return f"{model.name}:{hasher.hexdigest()}"
    except OSError:
        return f"{model.name}:missing"
