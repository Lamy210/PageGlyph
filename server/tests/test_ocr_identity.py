from __future__ import annotations

from pathlib import Path

from pageglyph.ocr.base import OcrEngine
from pageglyph.ocr.hybrid import HybridOcrEngine
from pageglyph.ocr.rapidocr import RapidOcrEngine
from pageglyph.ocr.tesseract import TesseractEngine
from pageglyph.ocr.vision import VisionOcrEngine


class IdentifiedEngine(OcrEngine):
    def __init__(self, name: str, identity: str) -> None:
        self.name = name
        self._identity = identity

    @property
    def cache_identity(self) -> str:
        return self._identity

    def _recognize(self, image, languages):  # type: ignore[no-untyped-def]
        raise NotImplementedError


def test_rapidocr_identity_tracks_explicit_weights(tmp_path: Path):
    model = tmp_path / "det.onnx"
    model.write_bytes(b"first weights")

    first = RapidOcrEngine(det_model=str(model), lang="en").cache_identity
    model.write_bytes(b"second weights")
    second = RapidOcrEngine(det_model=str(model), lang="en").cache_identity

    assert first != second
    assert "rapidocr|" in first
    assert "lang=en" in first


def test_rapidocr_identity_is_stable_for_one_instance(tmp_path: Path):
    model = tmp_path / "rec.onnx"
    model.write_bytes(b"weights")
    engine = RapidOcrEngine(rec_model=str(model))

    assert engine.cache_identity == engine.cache_identity


def test_hybrid_identity_includes_children_and_routing():
    engine = HybridOcrEngine(
        fast=IdentifiedEngine("vision", "vision|os"),
        robust=IdentifiedEngine("rapidocr", "rapidocr|pkg"),
    )

    identity = engine.cache_identity

    assert f"hybrid-v{engine.routing_version}" in identity
    assert "fast=vision|os" in identity
    assert "robust=rapidocr|pkg" in identity


def test_vision_identity_is_namespaced():
    assert VisionOcrEngine().cache_identity.startswith("vision|")


def test_tesseract_identity_survives_a_missing_binary():
    engine = TesseractEngine(cmd="pageglyph-missing-tesseract")

    assert engine.cache_identity == "tesseract|pageglyph-missing-tesseract"
