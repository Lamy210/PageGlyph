from __future__ import annotations

from PIL import Image

from pageglyph.core.types import OcrResult, Rect, TextLine
from pageglyph.ocr.base import OcrEngine
from pageglyph.ocr.hybrid import HybridOcrEngine


class NamedEngine(OcrEngine):
    def __init__(self, name: str) -> None:
        self.name = name
        self.calls = 0

    def _recognize(self, image, languages):
        self.calls += 1
        return OcrResult(
            lines=[TextLine(text=self.name, rect=Rect(1, 1, 20, 10), score=1.0)],
            engine=self.name,
        )


def test_hybrid_uses_vision_for_latin_portrait():
    fast, robust = NamedEngine("vision"), NamedEngine("rapidocr")
    engine = HybridOcrEngine(fast=fast, robust=robust)
    result = engine.recognize(Image.new("RGB", (600, 1200)), ["en"])
    assert result.engine == "vision+rapidocr"
    assert fast.calls == 1
    assert robust.calls == 0


def test_hybrid_uses_rapidocr_for_cjk_portrait():
    fast, robust = NamedEngine("vision"), NamedEngine("rapidocr")
    engine = HybridOcrEngine(fast=fast, robust=robust)
    result = engine.recognize(Image.new("RGB", (600, 1200)), ["ja"])
    assert result.engine == "rapidocr"
    assert fast.calls == 0
    assert robust.calls == 1


class EmptyEngine(NamedEngine):
    def _recognize(self, image, languages):
        self.calls += 1
        return OcrResult(lines=[], engine=self.name)


def test_hybrid_falls_back_to_fast_when_robust_finds_nothing():
    fast, robust = NamedEngine("vision"), EmptyEngine("rapidocr")
    engine = HybridOcrEngine(fast=fast, robust=robust)
    result = engine.recognize(Image.new("RGB", (600, 1200)), ["ja"])
    assert result.lines
    assert result.engine == "vision+rapidocr"
    assert engine.last_diagnostics["route"] == "fallback"


def test_hybrid_keeps_empty_when_both_find_nothing():
    fast, robust = EmptyEngine("vision"), EmptyEngine("rapidocr")
    engine = HybridOcrEngine(fast=fast, robust=robust)
    result = engine.recognize(Image.new("RGB", (600, 1200)), ["ja"])
    assert result.lines == []
