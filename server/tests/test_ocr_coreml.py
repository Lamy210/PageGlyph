from __future__ import annotations

import platform
import sys
import types
from typing import ClassVar

import pytest
from PIL import Image, ImageDraw, ImageFont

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


def _integration_image() -> Image.Image:
    image = Image.new("RGB", (480, 200), "white")
    draw = ImageDraw.Draw(image)
    draw.text((20, 40), "Hello PageGlyph", font=ImageFont.load_default(size=36), fill="black")
    return image


def _session_providers(engine: object) -> list[str]:
    session = getattr(getattr(engine, "session", None), "session", None)
    assert session is not None
    return list(session.get_providers())


@pytest.mark.integration
def test_real_rapidocr_accepts_the_coreml_key_and_selects_the_provider():
    pytest.importorskip("rapidocr")
    onnxruntime = pytest.importorskip("onnxruntime")
    if platform.system() != "Darwin":
        pytest.skip("CoreML is only available on macOS")
    if "CoreMLExecutionProvider" not in onnxruntime.get_available_providers():
        pytest.skip("onnxruntime was built without the CoreML provider")

    engine = RapidOcrEngine(use_coreml=True)
    engine._get_engine()
    assert bool(engine._engine.cfg.EngineConfig.onnxruntime.use_coreml) is True

    result = engine.recognize(_integration_image(), ["en"])
    assert result.lines
    for stage in (engine._engine.text_det, engine._engine.text_cls, engine._engine.text_rec):
        assert "CoreMLExecutionProvider" in _session_providers(stage)


@pytest.mark.integration
def test_real_rapidocr_default_settings_keep_coreml_off():
    pytest.importorskip("rapidocr")

    engine = build_ocr(OcrSettings())
    assert isinstance(engine, RapidOcrEngine)
    assert engine.use_coreml is False
    engine._get_engine()
    assert bool(engine._engine.cfg.EngineConfig.onnxruntime.use_coreml) is False

    result = engine.recognize(_integration_image(), ["en"])
    assert result.lines
    for stage in (engine._engine.text_det, engine._engine.text_cls, engine._engine.text_rec):
        assert "CoreMLExecutionProvider" not in _session_providers(stage)
