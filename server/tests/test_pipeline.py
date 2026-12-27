from __future__ import annotations

import io
import threading

import pytest
from PIL import Image

from pageglyph.core.types import TranslationRequest, TranslationResult
from pageglyph.image.io import DecodedImage, decode_image, encode_image
from pageglyph.translate.base import TranslationError, Translator


def test_pipeline_translates_and_counts(pipeline, sample_image, fake_translator):
    result = pipeline.translate_image(sample_image, source_lang="ja", target_lang="en")
    assert result.image
    assert result.media_type == "image/jpeg"
    assert result.groups
    assert result.groups[0].target.startswith("Hello, world")
    assert result.width == 640
    assert result.height == 320
    assert fake_translator.calls


def test_pipeline_reports_preview_details(pipeline, sample_image):
    seen = []
    pipeline.translate_image(
        sample_image,
        source_lang="ja",
        target_lang="en",
        on_details=lambda payload: seen.append(payload),
    )
    assert seen
    assert seen[0]["width"] == 640
    assert any("preview" in item for item in seen)
    assert any("targets" in item for item in seen)


def test_page_context_is_injected_without_a_glossary(pipeline, sample_image, fake_translator):
    pipeline.settings.translate.page_context = True
    pipeline.settings.translate.glossary_path = ""
    pipeline.translate_image(sample_image, source_lang="ja", target_lang="en")
    assert fake_translator.contexts
    assert "Keep names, titles, ranks" in fake_translator.contexts[0]


def test_page_context_can_be_disabled(pipeline, sample_image, fake_translator):
    pipeline.settings.translate.page_context = False
    pipeline.translate_image(sample_image, source_lang="ja", target_lang="en")
    assert fake_translator.contexts == [""]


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


class TilingFakeOcr:
    name = "fake-ocr"
    available = True

    def __init__(self):
        self.calls = []

    def recognize(self, image, languages, *, max_side=3000):
        from pageglyph.core.types import OcrResult, Rect, TextLine

        self.calls.append(image.size)
        return OcrResult(
            lines=[TextLine(text="line", rect=Rect(10, 10, 100, 20), score=0.9)],
            engine=self.name,
        )


def test_tall_webtoon_is_tiled_at_native_resolution():
    from pageglyph.ocr.base import OcrEngine

    class TilingEngine(OcrEngine):
        name = "fake"

        def __init__(self):
            self.calls = []

        def _recognize(self, image, languages):
            from pageglyph.core.types import OcrResult, Rect, TextLine

            self.calls.append(image.size)
            return OcrResult(
                lines=[TextLine(text="line", rect=Rect(10, 10, 100, 20), score=0.9)],
                engine=self.name,
            )

    engine = TilingEngine()
    from PIL import Image

    result = engine.recognize(Image.new("RGB", (690, 8785)), ["en"], max_side=3000)
    assert result.engine.startswith("tiled:")
    assert len(engine.calls) >= 3
    assert all(height <= 3000 for _width, height in engine.calls)
    assert max(line.rect.y for line in result.lines) > 3000


def test_normal_page_is_not_tiled():
    from pageglyph.ocr.base import OcrEngine

    class SingleEngine(OcrEngine):
        name = "fake"

        def __init__(self):
            self.calls = 0

        def _recognize(self, image, languages):
            from pageglyph.core.types import OcrResult, Rect, TextLine

            self.calls += 1
            return OcrResult(
                lines=[TextLine(text="line", rect=Rect(1, 1, 10, 10))], engine=self.name
            )

    engine = SingleEngine()
    from PIL import Image

    result = engine.recognize(Image.new("RGB", (900, 1300)), ["ja"], max_side=3000)
    assert engine.calls == 1
    assert result.engine == "fake"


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


def test_tiled_ocr_can_refine_latin_lines():
    from PIL import Image

    from pageglyph.core.types import OcrResult, Rect, TextLine
    from pageglyph.ocr.base import OcrEngine

    class RefiningEngine(OcrEngine):
        name = "refining"
        line_reocr = True

        def _recognize(self, image, languages):
            text = "WRONG" if image.height > 300 else "RIGHT"
            return OcrResult(
                lines=[TextLine(text=text, rect=Rect(10, 10, 100, 20), score=0.9)],
                engine=self.name,
            )

    result = RefiningEngine().recognize(Image.new("RGB", (690, 8785)), ["en"], max_side=3000)
    assert result.engine.startswith("tiled:")
    assert result.lines[0].text == "RIGHT"


def test_translate_image_can_be_cancelled(pipeline, sample_image):
    from pageglyph.translate.base import TranslationCancelled

    event = threading.Event()
    event.set()
    with pytest.raises(TranslationCancelled):
        pipeline.translate_image(
            sample_image,
            source_lang="ja",
            target_lang="en",
            cancel_event=event,
        )


def test_translate_texts_preserves_duplicate_order(pipeline, fake_translator):
    fake_translator.mapping = {"A": "one", "B": "two"}

    translations, _translator, called = pipeline.translate_texts(
        ["A", "A", "B"], source_lang="en", target_lang="ja"
    )

    assert translations == ["one", "one", "two"]
    assert fake_translator.calls == [["A", "B"]]
    assert called is True


def test_translate_texts_mixes_cache_and_missing_in_order(pipeline, fake_translator):
    fake_translator.mapping = {"A": "one", "B": "two"}
    pipeline.translate_texts(["A"], source_lang="en", target_lang="ja")
    fake_translator.calls.clear()

    translations, _translator, called = pipeline.translate_texts(
        ["A", "B"], source_lang="en", target_lang="ja"
    )

    assert translations == ["one", "two"]
    assert fake_translator.calls == [["B"]]
    assert called is True


def test_translation_cache_uses_model_revision(pipeline, fake_translator):
    fake_translator.mapping = {"A": "one"}

    pipeline.settings.translate.model_revision = "weights-a"
    pipeline.translate_texts(["A"], source_lang="en", target_lang="ja")
    pipeline.settings.translate.model_revision = "weights-b"
    pipeline.translate_texts(["A"], source_lang="en", target_lang="ja")

    assert fake_translator.calls == [["A"], ["A"]]


def test_pipeline_segment_ids_off_by_default(pipeline):
    seen = {}

    class Structured(Translator):
        name = "structured-off"
        model = "s-1"
        supports_segment_ids = True

        def _translate(self, request: TranslationRequest) -> TranslationResult:
            seen["ids"] = request.segment_ids
            return TranslationResult(
                texts=[f"[{text}]" for text in request.texts],
                engine=self.name,
                model=self.model,
            )

    pipeline.translate_texts(["A"], source_lang="en", target_lang="ja", translator=Structured())
    assert seen["ids"] is None


def test_pipeline_assigns_segment_ids_for_structured_translators(pipeline):
    pipeline.settings.translate.segment_ids = True
    seen = {}

    class Structured(Translator):
        name = "structured"
        model = "s-1"
        supports_segment_ids = True

        def _translate(self, request: TranslationRequest) -> TranslationResult:
            seen["ids"] = list(request.segment_ids or [])
            return TranslationResult(
                texts=[f"[{text}]" for text in request.texts],
                engine=self.name,
                model=self.model,
            )

    translator = Structured()
    translations, _used, _called = pipeline.translate_texts(
        ["A", "B", "A"], source_lang="en", target_lang="ja", translator=translator
    )

    assert translations == ["[A]", "[B]", "[A]"]
    assert seen["ids"] == ["s0", "s1"]


def test_empty_translation_is_rejected_and_not_cached(pipeline):
    class Empty(Translator):
        name = "empty"
        model = "e-1"

        def __init__(self) -> None:
            self.calls = 0

        def _translate(self, request: TranslationRequest) -> TranslationResult:
            self.calls += 1
            return TranslationResult(
                texts=[""] * len(request.texts), engine=self.name, model=self.model
            )

    translator = Empty()
    for _ in range(2):
        with pytest.raises(TranslationError):
            pipeline.translate_texts(
                ["A"], source_lang="en", target_lang="ja", translator=translator
            )
    assert translator.calls == 2


def test_per_request_glossary_is_forwarded_and_cached(pipeline, fake_translator):
    fake_translator.mapping = {"A": "one"}

    pipeline.translate_texts(["A"], source_lang="en", target_lang="ja", glossary={"A": "X"})
    assert fake_translator.glossaries[-1] == {"A": "X"}

    pipeline.translate_texts(["A"], source_lang="en", target_lang="ja", glossary={"A": "Y"})
    assert len(fake_translator.calls) == 2

    pipeline.translate_texts(["A"], source_lang="en", target_lang="ja", glossary={"A": "Y"})
    assert len(fake_translator.calls) == 2


def test_render_cache_uses_model_revision(pipeline, fake_translator):
    fake_translator.mapping = {"こんにちは世界": "Hello"}

    pipeline.settings.translate.model_revision = "weights-a"
    first = pipeline.translate_image(_raw_less_image("white"), source_lang="ja", target_lang="en")
    pipeline.settings.translate.model_revision = "weights-b"
    second = pipeline.translate_image(_raw_less_image("white"), source_lang="ja", target_lang="en")

    assert first.cached is False
    assert second.cached is False


def test_translate_texts_detects_source_when_auto(pipeline, fake_translator, monkeypatch):
    seen = {}
    original = fake_translator._translate

    def capture(request):
        seen["source"] = request.source_lang
        return original(request)

    monkeypatch.setattr(fake_translator, "_translate", capture)
    pipeline.translate_texts(["こんにちは世界"], source_lang="auto", target_lang="en")
    assert seen["source"] == "ja"


def _raw_less_image(color: str) -> DecodedImage:
    """An in-memory page with no source bytes, as the PDF path builds them."""
    return DecodedImage(
        image=Image.new("RGB", (320, 160), color),
        raw=b"",
        media_type="image/png",
        width=320,
        height=160,
    )


def test_ocr_cache_distinguishes_raw_less_images(pipeline, fake_ocr):
    first = _raw_less_image("white")
    second = _raw_less_image("black")

    pipeline.ocr_image(first, source_lang="ja")
    pipeline.ocr_image(second, source_lang="ja")

    assert fake_ocr.calls == 2

    # The same input still hits the cache: the digest is stable, not random.
    pipeline.ocr_image(first, source_lang="ja")
    assert fake_ocr.calls == 2


def test_ocr_cache_key_includes_model_revision(pipeline, fake_ocr):
    page = _raw_less_image("white")

    pipeline.settings.ocr.model_revision = "revision-a"
    pipeline.ocr_image(page, source_lang="ja")
    pipeline.settings.ocr.model_revision = "revision-b"
    pipeline.ocr_image(page, source_lang="ja")

    assert fake_ocr.calls == 2


def test_ocr_cache_key_includes_engine_identity(pipeline, fake_ocr, monkeypatch):
    page = _raw_less_image("white")

    monkeypatch.setattr(
        type(fake_ocr), "cache_identity", property(lambda self: "engine-a"), raising=False
    )
    pipeline.ocr_image(page, source_lang="ja")
    monkeypatch.setattr(
        type(fake_ocr), "cache_identity", property(lambda self: "engine-b"), raising=False
    )
    pipeline.ocr_image(page, source_lang="ja")

    assert fake_ocr.calls == 2


def test_ocr_cache_key_includes_preprocess_version(pipeline, fake_ocr, monkeypatch):
    page = _raw_less_image("white")

    pipeline.ocr_image(page, source_lang="ja")
    monkeypatch.setattr("pageglyph.core.pipeline.OCR_PREPROCESS_VERSION", 999)
    pipeline.ocr_image(page, source_lang="ja")

    assert fake_ocr.calls == 2


def test_ocr_cache_key_includes_line_reocr(pipeline, fake_ocr):
    page = _raw_less_image("white")

    pipeline.settings.ocr.line_reocr = True
    pipeline.ocr_image(page, source_lang="ja")
    pipeline.settings.ocr.line_reocr = False
    pipeline.ocr_image(page, source_lang="ja")

    assert fake_ocr.calls == 2


def test_image_cache_can_be_disabled(pipeline):
    pipeline.settings.cache.store_images = False
    page = _raw_less_image("white")

    first = pipeline.translate_image(page, source_lang="ja", target_lang="en")
    second = pipeline.translate_image(page, source_lang="ja", target_lang="en")

    assert first.cached is False
    assert second.cached is False
    assert pipeline.cache.stats()["images"]["entries"] == 0


def test_render_cache_distinguishes_raw_less_images(pipeline):
    first = pipeline.translate_image(_raw_less_image("white"), source_lang="ja", target_lang="en")
    second = pipeline.translate_image(_raw_less_image("black"), source_lang="ja", target_lang="en")

    assert first.cached is False
    assert second.cached is False
    assert second.image != first.image


def test_render_cache_hits_for_identical_pixels(pipeline):
    first = pipeline.translate_image(_raw_less_image("white"), source_lang="ja", target_lang="en")
    second = pipeline.translate_image(_raw_less_image("white"), source_lang="ja", target_lang="en")

    assert first.cached is False
    assert second.cached is True


def test_content_digest_includes_palette():
    first = Image.new("P", (16, 16), 0)
    first.putpalette([0, 0, 0] * 256)
    second = Image.new("P", (16, 16), 0)
    second.putpalette([255, 0, 0] * 256)

    def wrap(image: Image.Image) -> DecodedImage:
        return DecodedImage(image=image, raw=b"", media_type="image/png", width=16, height=16)

    # Palette indices alone are not enough identity: two palettes can differ
    # while the index buffer is identical.
    assert wrap(first).content_digest != wrap(second).content_digest


def test_render_cache_hit_restores_groups(pipeline):
    first = pipeline.translate_image(_raw_less_image("white"), source_lang="ja", target_lang="en")
    second = pipeline.translate_image(_raw_less_image("white"), source_lang="ja", target_lang="en")

    assert first.cached is False
    assert second.cached is True
    assert len(second.groups) == len(first.groups) > 0
    assert len(second.lines) > 0
    assert second.groups[0].target == first.groups[0].target


def test_render_cache_distinguishes_output_format(pipeline):
    jpeg = pipeline.translate_image(
        _raw_less_image("white"), source_lang="ja", target_lang="en", output_format="jpeg"
    )
    png = pipeline.translate_image(
        _raw_less_image("white"), source_lang="ja", target_lang="en", output_format="png"
    )

    assert jpeg.media_type == "image/jpeg"
    assert png.media_type == "image/png"
    assert png.cached is False


def test_render_cache_distinguishes_image_quality(pipeline):
    pipeline.settings.image.quality = 90
    high = pipeline.translate_image(_raw_less_image("white"), source_lang="ja", target_lang="en")
    pipeline.settings.image.quality = 60
    low = pipeline.translate_image(_raw_less_image("white"), source_lang="ja", target_lang="en")

    assert high.cached is False
    assert low.cached is False
    assert low.image != high.image


def test_translate_texts_does_not_cache_invalid_batch(pipeline):
    class ShortTranslator(Translator):
        name = "short"
        model = "short-1"

        def __init__(self) -> None:
            self.calls = 0

        def _translate(self, request: TranslationRequest) -> TranslationResult:
            self.calls += 1
            return TranslationResult(texts=request.texts[:-1], engine=self.name, model=self.model)

    translator = ShortTranslator()
    for _ in range(2):
        with pytest.raises(TranslationError):
            pipeline.translate_texts(
                ["first", "second"],
                source_lang="en",
                target_lang="ja",
                translator=translator,
            )

    # A rejected batch must not be cached; the model is asked again.
    assert translator.calls == 2


def test_pdf_pages_do_not_share_cache(pipeline):
    pytest.importorskip("pypdfium2")
    from pageglyph.pdf.translate import translate_pdf

    pages = [Image.new("RGB", (400, 300), color) for color in ("white", "black")]
    buffer = io.BytesIO()
    pages[0].save(
        buffer,
        format="PDF",
        save_all=True,
        append_images=pages[1:],
        resolution=72,
    )

    _output, results = translate_pdf(
        buffer.getvalue(),
        pipeline,
        pipeline.settings,
        source_lang="ja",
        target_lang="en",
    )

    assert len(results) == 2
    assert results[0].image != results[1].image


def test_pdf_rejects_pixel_bomb_before_rendering(pipeline):
    pytest.importorskip("pypdfium2")
    from pageglyph.pdf.translate import PdfError, translate_pdf

    buffer = io.BytesIO()
    Image.new("RGB", (400, 300), "white").save(buffer, format="PDF", resolution=72)
    pipeline.settings.pdf.max_pixels = 1000

    with pytest.raises(PdfError, match="pixels"):
        translate_pdf(
            buffer.getvalue(),
            pipeline,
            pipeline.settings,
            dpi=72,
        )


def test_pdf_rejects_out_of_range_dpi(pipeline):
    from pageglyph.pdf.translate import PdfError, translate_pdf

    with pytest.raises(PdfError, match="dpi"):
        translate_pdf(b"%PDF-1.4\n", pipeline, pipeline.settings, dpi=10)


def test_text_group_panel_id_round_trip():
    """TextGroup.to_dict() and _restore_groups() must preserve panel_id."""
    from pageglyph.core.pipeline import _restore_groups
    from pageglyph.core.types import Rect, TextGroup, TextLine

    line = TextLine(text="hello", rect=Rect(0, 0, 100, 20))
    group = TextGroup(
        lines=[line],
        text="hello",
        rect=Rect(0, 0, 100, 20),
        direction="horizontal",
        target="translated",
        id=0,
        panel_id=3,
    )
    serialized = [group.to_dict()]
    restored = _restore_groups(serialized)
    assert len(restored) == 1
    assert restored[0].panel_id == 3


def test_text_group_panel_id_none_omitted_from_dict():
    """When panel_id is None, it should not appear in the serialized dict."""
    from pageglyph.core.types import Rect, TextGroup, TextLine

    line = TextLine(text="hello", rect=Rect(0, 0, 100, 20))
    group = TextGroup(
        lines=[line],
        text="hello",
        rect=Rect(0, 0, 100, 20),
        panel_id=None,
    )
    d = group.to_dict()
    assert "panelId" not in d
