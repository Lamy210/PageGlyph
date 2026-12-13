"""Manga-specific translation pipeline components.

P0 core features:
- Bubble detection (speech/thought/sound-effect regions)
- Text type classification (serifu/onoma/narration)
- Glossary and translation memory (SQLite-backed)
- Manual edit API for OCR/translation corrections
- Per-bubble image restoration
"""

from pageglyph.manga.bubbles import BubbleDetector, BubbleRegion
from pageglyph.manga.classifier import TextType, TextTypeClassifier
from pageglyph.manga.memory import GlossaryStore, TranslationMemory
from pageglyph.manga.restore import BubbleRestorer

__all__ = [
    "BubbleDetector",
    "BubbleRegion",
    "BubbleRestorer",
    "GlossaryStore",
    "TextType",
    "TextTypeClassifier",
    "TranslationMemory",
]
