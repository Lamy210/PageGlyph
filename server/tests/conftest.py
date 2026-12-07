from __future__ import annotations

import io

import pytest
from PIL import Image, ImageDraw, ImageFont
from starlette.testclient import TestClient

from fakes import FakeOcr, FakeTranslator
from pageglyph.app import create_app
from pageglyph.config import CacheSettings, OcrSettings, Settings, TranslateSettings
from pageglyph.core.cache import Cache
from pageglyph.core.pipeline import Pipeline


@pytest.fixture()
def settings(tmp_path):
    config = Settings(
        home=tmp_path,
        cache=CacheSettings(enabled=False, path=str(tmp_path / "cache.sqlite3")),
        ocr=OcrSettings(provider="rapidocr", group_lines=True),
        translate=TranslateSettings(provider="none", target_lang="en", batch_size=8),
    )
    config.ensure_dirs()
    return config


@pytest.fixture()
def fake_ocr():
    return FakeOcr()


@pytest.fixture()
def fake_translator():
    return FakeTranslator()


@pytest.fixture()
def pipeline(settings, fake_ocr, fake_translator):
    cache = Cache(settings.cache_path(), enabled=True)
    return Pipeline(settings, ocr=fake_ocr, translator=fake_translator, cache=cache)


@pytest.fixture()
def client(settings, pipeline):
    app = create_app(settings, pipeline)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def sample_image() -> bytes:
    image = Image.new("RGB", (640, 320), "white")
    draw = ImageDraw.Draw(image)
    japanese = (
        ImageFont.truetype("/System/Library/Fonts/AquaKana.ttc", 40)
        if _font_exists("/System/Library/Fonts/AquaKana.ttc")
        else ImageFont.load_default()
    )
    draw.text((30, 40), "こんにちは世界", font=japanese, fill="black")
    draw.text((30, 130), "二行目のテキスト", font=japanese, fill="black")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _font_exists(path: str) -> bool:
    from pathlib import Path

    return Path(path).is_file()


@pytest.fixture()
def sample_data_uri(sample_image: bytes) -> str:
    import base64

    return "data:image/png;base64," + base64.b64encode(sample_image).decode()
