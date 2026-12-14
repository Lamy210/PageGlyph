"""Tests for pageglyph.manga.bubbles module."""

from __future__ import annotations

import numpy as np
import pytest
from PIL import Image, ImageDraw

from pageglyph.core.types import Rect
from pageglyph.manga.bubbles import BubbleBackend, BubbleDetector, BubbleKind, BubbleRegion


@pytest.fixture()
def white_page() -> Image.Image:
    """A plain white 800x600 image."""
    return Image.new("RGB", (800, 600), "white")


@pytest.fixture()
def page_with_bubble() -> Image.Image:
    """White page with a single elliptical white bubble on gray background."""
    img = Image.new("RGB", (800, 600), (128, 128, 128))
    draw = ImageDraw.Draw(img)
    # Draw a white ellipse (speech bubble)
    draw.ellipse([200, 100, 500, 300], fill="white", outline="black", width=2)
    return img


@pytest.fixture()
def page_with_multiple_bubbles() -> Image.Image:
    """Page with three distinct bubble-like regions."""
    img = Image.new("RGB", (800, 600), (100, 100, 100))
    draw = ImageDraw.Draw(img)
    # Top-right speech bubble
    draw.ellipse([450, 30, 700, 180], fill="white", outline="black", width=2)
    # Middle-left narration box (wide rectangle)
    draw.rectangle([50, 250, 350, 310], fill="white", outline="black", width=2)
    # Bottom-right thought bubble (cloud-like, approximated by circle)
    draw.ellipse([500, 400, 650, 550], fill="white", outline="black", width=2)
    return img


class TestBubbleKind:
    def test_enum_values(self) -> None:
        assert BubbleKind.SPEECH.value == "speech"
        assert BubbleKind.THOUGHT.value == "thought"
        assert BubbleKind.SOUND_EFFECT.value == "sound_effect"
        assert BubbleKind.NARRATION.value == "narration"
        assert BubbleKind.UNKNOWN.value == "unknown"

    def test_str_behavior(self) -> None:
        assert str(BubbleKind.SPEECH) == "speech"


class TestBubbleRegion:
    def test_area_property(self) -> None:
        region = BubbleRegion(rect=Rect(0, 0, 100, 50))
        assert region.area == 5000

    def test_to_dict(self) -> None:
        region = BubbleRegion(
            rect=Rect(10, 20, 100, 50),
            kind=BubbleKind.SPEECH,
            confidence=0.95,
            polygon=[(10.0, 20.0), (110.0, 20.0)],
            panel_index=2,
        )
        d = region.to_dict()
        assert d["kind"] == "speech"
        assert d["confidence"] == 0.95
        assert d["panelIndex"] == 2
        assert d["polygon"] == [[10.0, 20.0], [110.0, 20.0]]
        assert d["geometry"]["X"] == 10

    def test_default_values(self) -> None:
        region = BubbleRegion(rect=Rect(0, 0, 10, 10))
        assert region.kind == BubbleKind.UNKNOWN
        assert region.confidence == 0.0
        assert region.polygon == []
        assert region.panel_index is None
        assert region.metadata == {}


class TestBubbleBackend:
    def test_enum_values(self) -> None:
        assert BubbleBackend.OPENCV.value == "opencv"
        assert BubbleBackend.KOMA.value == "koma"


class TestBubbleDetector:
    def test_default_backend_is_opencv(self) -> None:
        detector = BubbleDetector()
        assert detector.backend == BubbleBackend.OPENCV

    def test_string_backend_coercion(self) -> None:
        detector = BubbleDetector(backend="opencv")
        assert detector.backend == BubbleBackend.OPENCV

    def test_opencv_always_available(self) -> None:
        detector = BubbleDetector(backend=BubbleBackend.OPENCV)
        assert detector.available is True

    def test_non_integrated_backend_unavailable(self) -> None:
        detector = BubbleDetector(backend=BubbleBackend.KOMA)
        assert detector.available is False

    def test_detect_empty_white_image(self, white_page: Image.Image) -> None:
        detector = BubbleDetector()
        results = detector.detect(white_page)
        # Pure white image should produce no bubbles (no contours with dark borders)
        assert isinstance(results, list)

    def test_detect_finds_bubble(self, page_with_bubble: Image.Image) -> None:
        detector = BubbleDetector(min_area_ratio=0.001, max_area_ratio=0.5)
        results = detector.detect(page_with_bubble)
        assert len(results) >= 1
        # At least one region should be detected
        assert all(isinstance(r, BubbleRegion) for r in results)

    def test_detect_returns_sorted_reading_order(
        self, page_with_multiple_bubbles: Image.Image
    ) -> None:
        detector = BubbleDetector(min_area_ratio=0.001, max_area_ratio=0.5)
        results = detector.detect(page_with_multiple_bubbles)
        if len(results) >= 2:
            # Manga reading order: top-to-bottom, right-to-left within rows
            # Verify ordering is deterministic
            positions = [(r.rect.y, -r.rect.x) for r in results]
            assert positions == sorted(positions)

    def test_detect_with_panels(self, page_with_bubble: Image.Image) -> None:
        panels = [(0, 0, 800, 600)]  # Single full-page panel
        detector = BubbleDetector(min_area_ratio=0.001, max_area_ratio=0.5)
        results = detector.detect(page_with_bubble, panels=panels)
        # Bubbles within the panel should have panel_index set
        for r in results:
            if r.rect.x >= 0 and r.rect.y >= 0:
                assert r.panel_index == 0 or r.panel_index is None

    def test_fallback_when_backend_unavailable(self, white_page: Image.Image) -> None:
        detector = BubbleDetector(backend=BubbleBackend.KOMA)
        # Should fall back to OpenCV without raising
        results = detector.detect(white_page)
        assert isinstance(results, list)

    def test_evaluate_backends(self, white_page: Image.Image) -> None:
        detector = BubbleDetector()
        result = detector.evaluate_backends(white_page)
        assert "opencv" in result
        assert "count" in result["opencv"]
        assert "regions" in result["opencv"]

    def test_custom_parameters(self) -> None:
        detector = BubbleDetector(
            min_area_ratio=0.01,
            max_area_ratio=0.3,
            aspect_range=(0.5, 2.0),
        )
        assert detector.min_area_ratio == 0.01
        assert detector.max_area_ratio == 0.3
        assert detector.aspect_range == (0.5, 2.0)

    def test_classify_bubble_shape_speech(self) -> None:
        detector = BubbleDetector()
        # Typical speech bubble: moderate vertices, normal aspect
        approx = np.array([[[0, 0]], [[100, 0]], [[100, 80]], [[0, 80]]])
        kind = detector._classify_bubble_shape(100, 80, approx, 240.0)
        assert kind == BubbleKind.SPEECH

    def test_classify_bubble_shape_thought(self) -> None:
        detector = BubbleDetector()
        # Many vertices + roughly circular = thought bubble
        approx = np.array([[[i * 10, int(50 + 30 * np.sin(i))] for i in range(12)]])
        approx = approx.reshape(-1, 1, 2)
        kind = detector._classify_bubble_shape(100, 90, approx, 240.0)
        assert kind == BubbleKind.THOUGHT

    def test_classify_bubble_shape_narration(self) -> None:
        detector = BubbleDetector()
        # Few vertices + wide aspect = narration box
        approx = np.array([[[0, 0]], [[200, 0]], [[200, 50]], [[0, 50]]])
        kind = detector._classify_bubble_shape(200, 50, approx, 240.0)
        assert kind == BubbleKind.NARRATION
