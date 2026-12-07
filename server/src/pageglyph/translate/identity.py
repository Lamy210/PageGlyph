"""Identity translator: OCR-only mode and deterministic tests."""

from __future__ import annotations

from pageglyph.core.types import TranslationRequest, TranslationResult

from .base import Translator


class IdentityTranslator(Translator):
    name = "none"
    model = "identity"

    def _translate(self, request: TranslationRequest) -> TranslationResult:
        return TranslationResult(texts=list(request.texts), engine=self.name, model=self.model)

    def translate_single(
        self, text: str, source_lang: str, target_lang: str, **kwargs: object
    ) -> str:
        return text
