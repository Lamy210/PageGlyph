from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFont

pytestmark = [pytest.mark.ocr, pytest.mark.integration]


def _font() -> ImageFont.ImageFont:
    for path in (
        "/System/Library/Fonts/AquaKana.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ):
        if Path(path).is_file():
            return ImageFont.truetype(path, 40)
    pytest.skip("no CJK font available")


def _image() -> Image.Image:
    image = Image.new("RGB", (640, 320), "white")
    draw = ImageDraw.Draw(image)
    font = _font()
    draw.text((30, 40), "こんにちは世界", font=font, fill="black")
    draw.text((30, 130), "Hello PageGlyph", font=ImageFont.load_default(size=36), fill="black")
    return image


def test_rapidocr_recognises_japanese_and_english():
    pytest.importorskip("rapidocr")
    from pageglyph.ocr.rapidocr import RapidOcrEngine

    engine = RapidOcrEngine()
    result = engine.recognize(_image(), ["ja", "en"])
    text = " ".join(line.text for line in result.lines)
    assert "こんにちは" in text
    assert "PageGlyph" in text or "Hello" in text
    assert result.elapsed_ms > 0


def test_rapidocr_vertical_columns():
    pytest.importorskip("rapidocr")
    from pageglyph.ocr.rapidocr import RapidOcrEngine

    image = Image.new("RGB", (400, 700), "white")
    draw = ImageDraw.Draw(image)
    font = _font()
    x = 300
    for column in ("こんにちは", "世界です"):
        y = 40
        for char in column:
            draw.text((x, y), char, font=font, fill="black")
            y += 60
        x -= 80
    result = RapidOcrEngine().recognize(image, ["ja"])
    assert result.lines
    assert any(line.direction == "vertical" for line in result.lines)


@pytest.mark.integration
def test_mlx_translation_if_configured(monkeypatch):
    model = __import__("os").environ.get("PAGEGLYPH_TEST_MLX_MODEL")
    if not model:
        pytest.skip("set PAGEGLYPH_TEST_MLX_MODEL to run a real MLX translation")
    from pageglyph.translate.mlx import MLXTranslator

    translator = MLXTranslator(model=model, batch_size=2)
    result = translator.translate(
        __import__("pageglyph.core.types", fromlist=["TranslationRequest"]).TranslationRequest(
            texts=["こんにちは世界"], source_lang="ja", target_lang="en"
        )
    )
    assert "hello" in result.texts[0].lower()
