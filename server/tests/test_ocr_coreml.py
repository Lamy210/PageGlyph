from __future__ import annotations

import sys
import types
from typing import ClassVar

from pageglyph.config import OcrSettings
from pageglyph.ocr import build_ocr
from pageglyph.ocr.rapidocr import RapidOcrEngine


class FakeRapidOCR:
    calls: ClassVar[list[FakeRapidOCR]] = []

    def __init__(self, *args, **kwargs) -> None:
        self.args = args
        self.kwargs = kwargs
        self.calls.append(self)


def install_fake_rapidocr(monkeypatch) -> None:
    module = types.ModuleType("rapidocr")
    module.RapidOCR = FakeRapidOCR  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "rapidocr", module)
    FakeRapidOCR.calls.clear()


def test_coreml_is_off_by_default(monkeypatch):
    install_fake_rapidocr(monkeypatch)

    RapidOcrEngine()._get_engine()

    assert FakeRapidOCR.calls[0].kwargs == {}


def test_coreml_sets_the_rapidocr_execution_provider(monkeypatch):
    install_fake_rapidocr(monkeypatch)

    RapidOcrEngine(use_coreml=True)._get_engine()

    params = FakeRapidOCR.calls[0].kwargs["params"]
    assert params["EngineConfig.onnxruntime.use_coreml"] is True


def test_coreml_is_part_of_the_ocr_cache_identity():
    assert "coreml=1" not in RapidOcrEngine().cache_identity
    assert "coreml=1" in RapidOcrEngine(use_coreml=True).cache_identity


def test_build_ocr_passes_the_coreml_setting():
    engine = build_ocr(OcrSettings(provider="rapidocr", use_coreml=True))

    assert isinstance(engine, RapidOcrEngine)
    assert engine.use_coreml is True
