"""Text type classifier for manga content.

Classifies OCR'd text lines into semantic categories:
- serifu (セリフ): Character dialogue/speech
- onoma (オノマトペ): Sound effects and mimetic words
- narration (ナレーション): Narrator text, captions
- title (タイトル): Chapter/page titles
- metadata: Author notes, timestamps, etc.

Uses rule-based heuristics in P0; ML classifier planned for P1.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from pageglyph.core.types import Rect, TextLine


class TextType(StrEnum):
    """Semantic classification of manga text."""

    SERIFU = "serifu"  # Dialogue/speech
    ONOMA = "onoma"  # Sound effects
    NARRATION = "narration"  # Narrator/caption
    TITLE = "title"  # Chapter/section titles
    METADATA = "metadata"  # Author notes, dates
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class ClassificationResult:
    """Result of classifying a text line."""

    text_type: TextType
    confidence: float
    signals: list[str]

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": self.text_type.value,
            "confidence": round(self.confidence, 3),
            "signals": self.signals,
        }


# Common Japanese sound effect patterns
_ONOMA_PATTERNS = [
    # Katakana onomatopoeia (common SFX)
    re.compile(r"^[\u30A0-\u30FF]{2,8}$"),  # Pure katakana, short
    # Repeated characters (ドドド, ガガガ)
    re.compile(r"^(.)\1{2,}$"),
    # Common SFX endings
    re.compile(r"[ッツ]$"),
    # Specific common SFX
    re.compile(r"^(ドン|バン|ガタ|ピカ|キラ|ふわ|ぐる|ざわ|しーん|ぱら|どき|はぁ|ふぅ|うぅ|あぁ)$"),
]

# Narration indicators
_NARRATION_BOX_RATIO = 1.8  # Wide aspect ratio suggests caption box
_NARRATION_POSITIONS = {"top", "bottom"}  # Typical narration placement

# Title indicators
_TITLE_MAX_LINES = 2
_TITLE_MIN_SIZE_RATIO = 0.05  # Large relative to page


class TextTypeClassifier:
    """Rule-based classifier for manga text types.

    P0 uses heuristics based on:
    - Text content patterns (kana, kanji, repetition)
    - Geometric properties (aspect ratio, size, position)
    - Context (bubble type, panel location)
    """

    def __init__(
        self,
        *,
        page_width: int = 0,
        page_height: int = 0,
    ) -> None:
        self.page_width = page_width
        self.page_height = page_height

    def classify(
        self,
        line: TextLine,
        *,
        bubble_kind: str | None = None,
        panel_position: str | None = None,
    ) -> ClassificationResult:
        """Classify a single text line.

        Args:
            line: The OCR'd text line with geometry.
            bubble_kind: Detected bubble type (speech, thought, etc.).
            panel_position: Position within panel (top, center, bottom, edge).

        Returns:
            Classification result with type, confidence, and evidence.
        """
        signals: list[str] = []
        scores: dict[TextType, float] = {t: 0.0 for t in TextType}

        text = line.text.strip()
        if not text:
            return ClassificationResult(TextType.UNKNOWN, 0.0, ["empty_text"])

        # Content-based signals
        self._score_content(text, scores, signals)

        # Geometry-based signals
        self._score_geometry(line.rect, scores, signals)

        # Context-based signals
        self._score_context(bubble_kind, panel_position, scores, signals)

        # Select highest-scoring type
        best_type = max(scores, key=scores.get)  # type: ignore[arg-type]
        best_score = scores[best_type]

        # Normalize confidence
        total = sum(scores.values()) or 1.0
        confidence = best_score / total if total > 0 else 0.0

        # Low confidence fallback
        if confidence < 0.3:
            best_type = TextType.UNKNOWN
            signals.append("low_confidence_fallback")

        return ClassificationResult(best_type, confidence, signals)

    def classify_batch(
        self,
        lines: list[TextLine],
        *,
        bubble_kinds: list[str | None] | None = None,
    ) -> list[ClassificationResult]:
        """Classify multiple text lines."""
        results = []
        for i, line in enumerate(lines):
            bk = bubble_kinds[i] if bubble_kinds and i < len(bubble_kinds) else None
            results.append(self.classify(line, bubble_kind=bk))
        return results

    def _score_content(
        self,
        text: str,
        scores: dict[TextType, float],
        signals: list[str],
    ) -> None:
        """Score based on text content patterns."""
        normalized = unicodedata.normalize("NFKC", text)

        # Onomatopoeia detection
        for pattern in _ONOMA_PATTERNS:
            if pattern.search(normalized):
                scores[TextType.ONOMA] += 3.0
                signals.append(f"onoma_pattern:{pattern.pattern[:20]}")
                break

        # Katakana ratio (high katakana = likely SFX or emphasis)
        katakana_count = sum(1 for c in normalized if "\u30a0" <= c <= "\u30ff")
        kana_ratio = katakana_count / max(1, len(normalized))
        if kana_ratio > 0.8 and len(normalized) <= 6:
            scores[TextType.ONOMA] += 2.0
            signals.append(f"high_katakana_ratio:{kana_ratio:.2f}")

        # Hiragana-heavy with particles = likely dialogue
        hiragana_count = sum(1 for c in normalized if "\u3040" <= c <= "\u309f")
        hiragana_ratio = hiragana_count / max(1, len(normalized))
        if hiragana_ratio > 0.4:
            scores[TextType.SERIFU] += 2.0
            signals.append(f"hiragana_heavy:{hiragana_ratio:.2f}")

        # Sentence-ending particles suggest dialogue
        dialogue_particles = {"か", "ね", "よ", "わ", "さ", "ぞ", "だ", "です", "ます"}
        if any(normalized.endswith(p) for p in dialogue_particles):
            scores[TextType.SERIFU] += 2.5
            signals.append("dialogue_particle")

        # Question/exclamation marks
        if "？" in normalized or "?" in normalized:
            scores[TextType.SERIFU] += 1.5
            signals.append("question_mark")
        if "！" in normalized or "!" in normalized:
            scores[TextType.SERIFU] += 1.0
            scores[TextType.ONOMA] += 0.5
            signals.append("exclamation_mark")

        # Kanji-heavy formal text = narration or title
        kanji_count = sum(1 for c in normalized if "\u4e00" <= c <= "\u9fff")
        kanji_ratio = kanji_count / max(1, len(normalized))
        if kanji_ratio > 0.6 and len(normalized) > 4:
            scores[TextType.NARRATION] += 1.5
            signals.append(f"kanji_heavy:{kanji_ratio:.2f}")

        # Short kanji-only = possible title
        if kanji_ratio > 0.8 and len(normalized) <= 8:
            scores[TextType.TITLE] += 2.0
            signals.append("short_kanji_title_candidate")

        # Metadata patterns (dates, numbers, author markers)
        if re.search(r"\d{4}[年/.-]\d{1,2}", normalized):
            scores[TextType.METADATA] += 3.0
            signals.append("date_pattern")
        if re.search(r"^(作|著|画|原作|翻訳)[:：]", normalized):
            scores[TextType.METADATA] += 3.0
            signals.append("author_marker")

    def _score_geometry(
        self,
        rect: Rect,
        scores: dict[TextType, float],
        signals: list[str],
    ) -> None:
        """Score based on geometric properties."""
        aspect = rect.width / max(1, rect.height)

        # Wide aspect ratio = narration caption
        if aspect > _NARRATION_BOX_RATIO:
            scores[TextType.NARRATION] += 2.0
            signals.append(f"wide_aspect:{aspect:.2f}")

        # Very tall = vertical text, likely dialogue or title
        if rect.height > rect.width * 2:
            scores[TextType.SERIFU] += 1.0
            signals.append("vertical_orientation")

        # Large size relative to page = title
        if self.page_width > 0 and self.page_height > 0:
            size_ratio = max(rect.width, rect.height) / max(self.page_width, self.page_height)
            if size_ratio > _TITLE_MIN_SIZE_RATIO:
                scores[TextType.TITLE] += 2.0
                signals.append(f"large_size:{size_ratio:.3f}")

        # Small isolated text = possible SFX
        if self.page_width > 0:
            area_ratio = rect.area / (self.page_width * max(1, self.page_height))
            if area_ratio < 0.005:
                scores[TextType.ONOMA] += 1.0
                signals.append(f"small_area:{area_ratio:.4f}")

        # Edge positioning = narration or metadata
        if self.page_height > 0:
            top_ratio = rect.y / self.page_height
            bottom_ratio = (rect.y + rect.height) / self.page_height
            if top_ratio < 0.08 or bottom_ratio > 0.92:
                scores[TextType.NARRATION] += 1.5
                scores[TextType.METADATA] += 1.0
                signals.append("edge_position")

    def _score_context(
        self,
        bubble_kind: str | None,
        panel_position: str | None,
        scores: dict[TextType, float],
        signals: list[str],
    ) -> None:
        """Score based on contextual information."""
        if bubble_kind:
            if bubble_kind == "speech":
                scores[TextType.SERIFU] += 3.0
                signals.append("speech_bubble")
            elif bubble_kind == "thought":
                scores[TextType.SERIFU] += 2.5
                signals.append("thought_bubble")
            elif bubble_kind == "narration":
                scores[TextType.NARRATION] += 3.0
                signals.append("narration_box")
            elif bubble_kind == "sound_effect":
                scores[TextType.ONOMA] += 3.0
                signals.append("sfx_region")

        if panel_position:
            if panel_position in {"top", "bottom"}:
                scores[TextType.NARRATION] += 1.0
                signals.append(f"panel_{panel_position}")
            elif panel_position == "edge":
                scores[TextType.ONOMA] += 1.0
                scores[TextType.METADATA] += 0.5
                signals.append("panel_edge")
