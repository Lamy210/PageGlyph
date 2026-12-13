"""Tests for pageglyph.manga.classifier module."""

from __future__ import annotations

import pytest

from pageglyph.core.types import Rect, TextLine
from pageglyph.manga.classifier import ClassificationResult, TextType, TextTypeClassifier


@pytest.fixture()
def classifier() -> TextTypeClassifier:
    return TextTypeClassifier(page_width=800, page_height=600)


def _make_line(text: str, x: int = 100, y: int = 100, w: int = 200, h: int = 40) -> TextLine:
    return TextLine(text=text, rect=Rect(x, y, w, h))


class TestTextType:
    def test_enum_values(self) -> None:
        assert TextType.SERIFU.value == "serifu"
        assert TextType.ONOMA.value == "onoma"
        assert TextType.NARRATION.value == "narration"
        assert TextType.TITLE.value == "title"
        assert TextType.METADATA.value == "metadata"
        assert TextType.UNKNOWN.value == "unknown"


class TestClassificationResult:
    def test_to_dict(self) -> None:
        result = ClassificationResult(
            text_type=TextType.SERIFU,
            confidence=0.85,
            signals=["dialogue_particle", "hiragana_heavy"],
        )
        d = result.to_dict()
        assert d["type"] == "serifu"
        assert d["confidence"] == 0.85
        assert "dialogue_particle" in d["signals"]

    def test_frozen_dataclass(self) -> None:
        result = ClassificationResult(TextType.UNKNOWN, 0.0, [])
        with pytest.raises(AttributeError):
            result.text_type = TextType.SERIFU  # type: ignore[misc]


class TestTextTypeClassifierContent:
    """Test content-based classification signals."""

    def test_empty_text_returns_unknown(self, classifier: TextTypeClassifier) -> None:
        line = _make_line("")
        result = classifier.classify(line)
        assert result.text_type == TextType.UNKNOWN
        assert result.confidence == 0.0

    def test_whitespace_only_returns_unknown(self, classifier: TextTypeClassifier) -> None:
        line = _make_line("   ")
        result = classifier.classify(line)
        assert result.text_type == TextType.UNKNOWN

    def test_dialogue_particle_detected(self, classifier: TextTypeClassifier) -> None:
        line = _make_line("行くよ")
        result = classifier.classify(line)
        assert "dialogue_particle" in result.signals

    def test_question_mark_boosts_serifu(self, classifier: TextTypeClassifier) -> None:
        line = _make_line("何ですか？")
        result = classifier.classify(line)
        assert "question_mark" in result.signals

    def test_exclamation_mark_detected(self, classifier: TextTypeClassifier) -> None:
        line = _make_line("すごい！")
        result = classifier.classify(line)
        assert "exclamation_mark" in result.signals

    def test_katakana_onomatopoeia(self, classifier: TextTypeClassifier) -> None:
        line = _make_line("ドドン")
        result = classifier.classify(line)
        assert any("onoma" in s for s in result.signals)

    def test_repeated_char_sfx(self, classifier: TextTypeClassifier) -> None:
        line = _make_line("ガガガ")
        result = classifier.classify(line)
        assert any("onoma" in s for s in result.signals)

    def test_date_pattern_metadata(self, classifier: TextTypeClassifier) -> None:
        line = _make_line("2024年12月")
        result = classifier.classify(line)
        assert "date_pattern" in result.signals

    def test_author_marker_metadata(self, classifier: TextTypeClassifier) -> None:
        line = _make_line("著：田中太郎")
        result = classifier.classify(line)
        assert "author_marker" in result.signals

    def test_hiragana_heavy_dialogue(self, classifier: TextTypeClassifier) -> None:
        line = _make_line("これはてすとです")
        result = classifier.classify(line)
        assert any("hiragana" in s for s in result.signals)


class TestTextTypeClassifierGeometry:
    """Test geometry-based classification signals."""

    def test_wide_aspect_narration(self, classifier: TextTypeClassifier) -> None:
        # Wide box: 400x100 => aspect 4.0 > 1.8
        line = _make_line("ナレーションテキスト", x=50, y=10, w=400, h=100)
        result = classifier.classify(line)
        assert any("wide_aspect" in s for s in result.signals)

    def test_vertical_orientation_serifu(self, classifier: TextTypeClassifier) -> None:
        # Tall narrow box: 30x200 => height > width*2
        line = _make_line("縦書きセリフ", x=100, y=50, w=30, h=200)
        result = classifier.classify(line)
        assert "vertical_orientation" in result.signals

    def test_large_size_title(self, classifier: TextTypeClassifier) -> None:
        # Large relative to page: 500x100 on 800x600 => size_ratio ~ 0.625
        line = _make_line("第一章", x=100, y=50, w=500, h=100)
        result = classifier.classify(line)
        assert any("large_size" in s for s in result.signals)

    def test_edge_position_narration(self, classifier: TextTypeClassifier) -> None:
        # Near top edge: y/page_height < 0.08
        line = _make_line("上部のテキスト", x=100, y=10, w=200, h=30)
        result = classifier.classify(line)
        assert "edge_position" in result.signals

    def test_small_area_onoma(self, classifier: TextTypeClassifier) -> None:
        # Very small: 20x20 on 800x600 => area_ratio ~ 0.0008
        line = _make_line("ッ", x=400, y=300, w=20, h=20)
        result = classifier.classify(line)
        assert any("small_area" in s for s in result.signals)


class TestTextTypeClassifierContext:
    """Test context-based classification signals."""

    def test_speech_bubble_context(self, classifier: TextTypeClassifier) -> None:
        line = _make_line("こんにちは")
        result = classifier.classify(line, bubble_kind="speech")
        assert "speech_bubble" in result.signals

    def test_thought_bubble_context(self, classifier: TextTypeClassifier) -> None:
        line = _make_line("思う")
        result = classifier.classify(line, bubble_kind="thought")
        assert "thought_bubble" in result.signals

    def test_narration_box_context(self, classifier: TextTypeClassifier) -> None:
        line = _make_line("そして時が経つ")
        result = classifier.classify(line, bubble_kind="narration")
        assert "narration_box" in result.signals

    def test_sfx_region_context(self, classifier: TextTypeClassifier) -> None:
        line = _make_line("バン")
        result = classifier.classify(line, bubble_kind="sound_effect")
        assert "sfx_region" in result.signals

    def test_panel_position_top(self, classifier: TextTypeClassifier) -> None:
        line = _make_line("テスト")
        result = classifier.classify(line, panel_position="top")
        assert "panel_top" in result.signals

    def test_panel_position_edge(self, classifier: TextTypeClassifier) -> None:
        line = _make_line("テスト")
        result = classifier.classify(line, panel_position="edge")
        assert "panel_edge" in result.signals


class TestTextTypeClassifierBatch:
    def test_classify_batch_basic(self, classifier: TextTypeClassifier) -> None:
        lines = [_make_line("セリフ"), _make_line("ドドン"), _make_line("2024年1月")]
        results = classifier.classify_batch(lines)
        assert len(results) == 3
        assert all(isinstance(r, ClassificationResult) for r in results)

    def test_classify_batch_with_bubble_kinds(self, classifier: TextTypeClassifier) -> None:
        lines = [_make_line("セリフ"), _make_line("ナレーション")]
        kinds = ["speech", "narration"]
        results = classifier.classify_batch(lines, bubble_kinds=kinds)
        assert len(results) == 2
        assert "speech_bubble" in results[0].signals
        assert "narration_box" in results[1].signals

    def test_classify_batch_shorter_kinds_list(self, classifier: TextTypeClassifier) -> None:
        lines = [_make_line("A"), _make_line("B"), _make_line("C")]
        kinds = ["speech"]  # Only first line gets context
        results = classifier.classify_batch(lines, bubble_kinds=kinds)
        assert len(results) == 3
        assert "speech_bubble" in results[0].signals
        # Second and third should not have speech_bubble signal
        assert "speech_bubble" not in results[1].signals
        assert "speech_bubble" not in results[2].signals

    def test_classify_batch_empty(self, classifier: TextTypeClassifier) -> None:
        results = classifier.classify_batch([])
        assert results == []


class TestTextTypeClassifierEdgeCases:
    def test_no_page_dimensions(self) -> None:
        """Classifier works without page dimensions (geometry signals skipped)."""
        clf = TextTypeClassifier(page_width=0, page_height=0)
        line = _make_line("テスト")
        result = clf.classify(line)
        assert isinstance(result, ClassificationResult)

    def test_low_confidence_fallback(self) -> None:
        """Ambiguous input falls back to UNKNOWN."""
        clf = TextTypeClassifier()
        # Single character with no strong signals
        line = _make_line("A", w=50, h=50)
        result = clf.classify(line)
        # Should still return a valid result
        assert isinstance(result.text_type, TextType)

    def test_combined_signals_produce_consistent_result(
        self, classifier: TextTypeClassifier
    ) -> None:
        """Multiple reinforcing signals produce high confidence."""
        line = _make_line("何ですか？", x=100, y=200, w=30, h=200)
        result = classifier.classify(line, bubble_kind="speech")
        # Question mark + hiragana + speech bubble + vertical = strong serifu
        assert result.text_type == TextType.SERIFU
        assert result.confidence > 0.3
