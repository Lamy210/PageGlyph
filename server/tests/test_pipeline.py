from __future__ import annotations

import io

from PIL import Image

from pageglyph.image.io import decode_image, encode_image


def test_pipeline_translates_and_counts(pipeline, sample_image, fake_translator):
    result = pipeline.translate_image(sample_image, source_lang="ja", target_lang="en")
    assert result.image
    assert result.media_type == "image/jpeg"
    assert result.groups
    assert result.groups[0].target.startswith("Hello, world")
    assert result.width == 640
    assert result.height == 320
    assert fake_translator.calls


def test_pipeline_reuses_translation_cache(pipeline, sample_image, fake_translator):
    pipeline.translate_image(sample_image, source_lang="ja", target_lang="en")
    first_calls = len(fake_translator.calls)
    second = pipeline.translate_image(sample_image, source_lang="ja", target_lang="en")
    assert len(fake_translator.calls) == first_calls
    assert second.cached is True
    assert second.img_map()["boxes"]
    stats = pipeline.cache.stats()
    assert stats["images"]["hits"] > 0


def test_pipeline_text_only(pipeline, sample_image):
    result = pipeline.translate_image(
        sample_image, source_lang="ja", target_lang="en", without_image=True
    )
    assert result.image == b""
    assert result.img_map()["boxes"]


def test_pipeline_region(pipeline, sample_image):
    region = pipeline.translate_region(sample_image, source_lang="ja", target_lang="en")
    assert region["source"]
    assert region["target"][0]["engine"] == "fake"


def test_image_encode_modes():
    image = Image.new("RGBA", (20, 20), (255, 0, 0, 128))
    for fmt, media in (("jpeg", "image/jpeg"), ("png", "image/png"), ("webp", "image/webp")):
        payload, content_type = encode_image(image, fmt=fmt)
        assert payload
        assert content_type == media


def test_decode_rejects_remote_urls():
    import pytest

    from pageglyph.image.io import ImageDecodeError

    with pytest.raises(ImageDecodeError):
        decode_image("https://example.com/a.png")


def test_pdf_translation(pipeline, settings, sample_image):
    from pageglyph.pdf.translate import translate_pdf

    image = Image.open(io.BytesIO(sample_image)).convert("RGB")
    pdf = io.BytesIO()
    image.save(pdf, format="PDF", resolution=150)
    output, pages = translate_pdf(
        pdf.getvalue(), pipeline, settings, source_lang="ja", target_lang="en"
    )
    assert output.startswith(b"%PDF")
    assert len(pages) == 1
    assert pages[0].boxes > 0
