"""Deterministic OCR/translation doubles for tests (no models required)."""

from __future__ import annotations

from pageglyph.core.types import OcrResult, Rect, TextLine, TranslationRequest, TranslationResult
from pageglyph.ocr.base import OcrEngine
from pageglyph.translate.base import Translator


class FakeOcr(OcrEngine):
    name = "fake-ocr"

    def __init__(self, lines: list[TextLine] | None = None) -> None:
        self.lines = lines or [
            TextLine(text="こんにちは世界", rect=Rect(30, 40, 280, 50), score=0.99),
            TextLine(text="二行目のテキスト", rect=Rect(30, 110, 260, 48), score=0.98),
        ]
        self.calls = 0

    def _recognize(self, image, languages):  # type: ignore[no-untyped-def]
        self.calls += 1
        return OcrResult(lines=[TextLine(**vars(line)) for line in self.lines], engine=self.name)


class FakeTranslator(Translator):
    name = "fake"
    model = "fake-1"

    def __init__(self, mapping: dict[str, str] | None = None) -> None:
        self.mapping = mapping or {
            "こんにちは世界": "Hello, world",
            "Hello, world": "こんにちは世界",
            "二行目のテキスト": "Second line of text",
            "こんにちは世界二行目のテキスト": "Hello, world. Second line of text.",
        }
        self.calls: list[list[str]] = []
        self.contexts: list[str] = []
        self.glossaries: list[dict[str, str]] = []

    def _translate(self, request: TranslationRequest) -> TranslationResult:
        self.calls.append(list(request.texts))
        self.contexts.append(request.context)
        self.glossaries.append(dict(request.glossary))
        return TranslationResult(
            texts=[
                self.mapping.get(text, f"[{request.target_lang}] {text}") for text in request.texts
            ],
            engine=self.name,
            model=self.model,
        )

    def chat(self, messages, **options):  # type: ignore[no-untyped-def]
        user = ""
        for message in reversed(messages):
            if message.get("role") == "user":
                user = str(message.get("content", ""))
                break
        return {
            "content": f"chat:{user}",
            "usage": {
                "prompt_tokens": len(user.split()),
                "completion_tokens": 3,
                "total_tokens": 0,
            },
            "model": self.model,
            "finish_reason": "stop",
        }


class FailingTranslator(Translator):
    name = "failing"
    model = "nope"

    def _translate(self, request: TranslationRequest) -> TranslationResult:
        raise RuntimeError("model unavailable")
