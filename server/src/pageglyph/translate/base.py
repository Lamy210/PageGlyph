"""Translator interface, response parsing and batch helpers."""

from __future__ import annotations

import contextlib
import json
import logging
import re
import time
from abc import ABC, abstractmethod
from typing import Any

from pageglyph.core.lang import normalize
from pageglyph.core.prompts import (
    PROMPT_VERSION,
    PromptBundle,
    build_batch_prompt,
    build_hymt_batch_prompt,
    build_hymt_single_prompt,
    build_single_prompt,
)
from pageglyph.core.types import TranslationRequest, TranslationResult

log = logging.getLogger(__name__)

_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


class TranslationError(RuntimeError):
    pass


class TranslationCancelled(TranslationError):
    """Raised when a client cancels a long page translation."""

    pass


class Translator(ABC):
    name: str = "unknown"
    model: str = ""
    #: "generic" or "hymt" (translation-specialised Hy-MT3 prompt format).
    prompt_profile: str = "generic"
    #: Structured providers return {"id", "text"} objects that can be validated
    #: against the requested segment IDs.
    supports_segment_ids: bool = False

    @property
    def cache_identity(self) -> str:
        """Identity for translation/render cache keys (no secrets)."""
        return f"{self.name}|{self.model}|{self.prompt_profile}|prompt-v{PROMPT_VERSION}"

    def close(self) -> None:  # noqa: B027 - intentional no-op default
        """Release provider resources (HTTP clients, sessions)."""

    def translate(self, request: TranslationRequest) -> TranslationResult:
        texts = [text for text in request.texts]
        if not texts:
            return TranslationResult(texts=[], engine=self.name, model=self.model)
        segment_ids = request.segment_ids
        if segment_ids is not None:
            if len(segment_ids) != len(texts):
                raise TranslationError("segment_ids length does not match texts")
            if any(not str(item).strip() for item in segment_ids):
                raise TranslationError("segment_ids must not be empty")
            if len(set(segment_ids)) != len(segment_ids):
                raise TranslationError("segment_ids must be unique")
        started = time.perf_counter()
        normalized = TranslationRequest(
            texts=texts,
            source_lang=normalize(request.source_lang),
            target_lang=normalize(request.target_lang),
            context=request.context,
            glossary=request.glossary,
            segment_ids=list(segment_ids) if segment_ids is not None else None,
        )
        try:
            result = self._translate(normalized)
        except TranslationError:
            raise
        except Exception as exc:
            raise TranslationError(f"{self.name} translation failed: {exc}") from exc
        if len(result.texts) != len(texts):
            raise TranslationError(
                f"{self.name} returned {len(result.texts)} translations for {len(texts)} segments"
            )
        for source, translated in zip(texts, result.texts, strict=True):
            if not isinstance(translated, str):
                raise TranslationError(f"{self.name} returned a non-string translation")
            if source.strip() and not translated.strip():
                raise TranslationError(f"{self.name} returned an empty translation")
        result.engine = result.engine or self.name
        result.model = result.model or self.model
        result.usage.setdefault("segments", len(texts))
        if segment_ids is not None:
            result.usage.setdefault("segment_ids", 1)
        result.usage.setdefault("elapsed_ms", round((time.perf_counter() - started) * 1000))
        return result

    @abstractmethod
    def _translate(self, request: TranslationRequest) -> TranslationResult: ...

    def translate_single(
        self, text: str, source_lang: str, target_lang: str, **kwargs: object
    ) -> str:
        return self.translate(
            TranslationRequest(
                texts=[text], source_lang=source_lang, target_lang=target_lang, **kwargs
            )  # type: ignore[arg-type]
        ).texts[0]

    def chat(self, messages: list[dict[str, Any]], **options: Any) -> dict[str, Any]:
        """Run a raw chat completion, if the backend supports it.

        Returns an OpenAI-shaped subset: ``content``, ``usage``, ``model`` and
        optionally ``finish_reason``.  Translation-only backends raise instead.
        """
        raise TranslationError(f"{self.name} does not support raw chat completions")

    def batch_prompt(self, request: TranslationRequest) -> PromptBundle:
        builder = build_hymt_batch_prompt if self.prompt_profile == "hymt" else build_batch_prompt
        return builder(
            request.texts,
            request.source_lang,
            request.target_lang,
            context=request.context,
            glossary=request.glossary,
            segment_ids=request.segment_ids,
        )

    def single_prompt(self, text: str, request: TranslationRequest) -> PromptBundle:
        builder = build_hymt_single_prompt if self.prompt_profile == "hymt" else build_single_prompt
        return builder(
            text,
            request.source_lang,
            request.target_lang,
            context=request.context,
            glossary=request.glossary,
        )


def _usable(parsed: list[str]) -> bool:
    return bool(parsed) and all(isinstance(item, str) and item.strip() for item in parsed)


def _id_items(value: object) -> list[tuple[str, str]] | None:
    """Extract (id, text) pairs from an ID-object response, or None.

    Returns None when the value is not an ID-object list.  Raises ValueError
    when ID objects are present but malformed, so a structured response can
    never silently fall back to positional parsing.
    """
    if isinstance(value, dict):
        for key in ("translations", "segments", "results", "targets"):
            nested = value.get(key)
            if isinstance(nested, list):
                result = _id_items(nested)
                if result is not None:
                    return result
        return None
    if not isinstance(value, list) or not value:
        return None
    if not all(isinstance(item, dict) for item in value):
        return None
    if not any("id" in item for item in value):
        return None
    items: list[tuple[str, str]] = []
    for item in value:
        segment_id = item.get("id")
        text = None
        for key in ("text", "translation", "target"):
            if isinstance(item.get(key), str):
                text = item[key]
                break
        if not isinstance(segment_id, str) or not segment_id.strip() or text is None:
            raise ValueError("malformed segment id object in translation response")
        items.append((segment_id, text))
    return items


def parse_json_translations(
    content: str,
    expected: int,
    expected_ids: list[str] | None = None,
) -> list[str]:
    """Parse a model response into exactly ``expected`` strings.

    Accepts a JSON array, an object with a ``translations`` key, or one
    translation per line as a last resort.  When ``expected_ids`` is given (or
    the response contains ID objects), IDs must be unique and; when expected
    IDs are given, must match exactly in order.  Raises ``ValueError`` when
    the result cannot be trusted, including empty translations.
    """
    cleaned = _FENCE_RE.sub("", content.strip()).strip()
    candidates: list[object] = []
    try:
        candidates.append(json.loads(cleaned))
    except json.JSONDecodeError:
        start = cleaned.find("[")
        end = cleaned.rfind("]")
        if start != -1 and end > start:
            with contextlib.suppress(json.JSONDecodeError):
                candidates.append(json.loads(cleaned[start : end + 1]))
        start_obj = cleaned.find("{")
        end_obj = cleaned.rfind("}")
        if start_obj != -1 and end_obj > start_obj:
            with contextlib.suppress(json.JSONDecodeError):
                candidates.append(json.loads(cleaned[start_obj : end_obj + 1]))

    for candidate in candidates:
        items = _id_items(candidate)
        if items is not None:
            ids = [segment_id for segment_id, _text in items]
            if len(set(ids)) != len(ids):
                raise ValueError("duplicate segment ids in translation response")
            if expected_ids is not None and ids != list(expected_ids):
                raise ValueError(f"segment ids mismatch: expected {list(expected_ids)}, got {ids}")
            texts = [text for _segment_id, text in items]
            if len(texts) != expected or not _usable(texts):
                raise ValueError("segment id response has wrong count or empty translations")
            return texts
        if expected_ids is not None:
            # Structured mode was requested but the model returned positional
            # output.  Accept it only through the strict positional checks
            # below; ID objects were already handled above.
            pass
        parsed = _coerce(candidate)
        if parsed is not None and len(parsed) == expected and _usable(parsed):
            return parsed
        if parsed is not None and len(parsed) == 1 and expected == 1 and _usable(parsed):
            return parsed

    # Fallback: numbered or newline-delimited output.
    lines = [
        re.sub(r"^\s*(?:[-*]|\d+[.)])\s*", "", line).strip().strip('"')
        for line in cleaned.splitlines()
        if line.strip()
    ]
    if len(lines) == expected:
        if not _usable(lines):
            raise ValueError("translation response contains empty segments")
        return lines
    if expected == 1 and lines:
        joined = " ".join(lines)
        if not joined.strip():
            raise ValueError("translation response is empty")
        return [joined]
    raise ValueError(f"expected {expected} translations, got {len(lines)} lines")


def _coerce(value: object) -> list[str] | None:
    if isinstance(value, list):
        if all(isinstance(item, str) for item in value):
            return [str(item) for item in value]
        if all(isinstance(item, dict) for item in value):
            keys = ("translation", "target", "text")
            collected: list[str] = []
            for item in value:
                assert isinstance(item, dict)
                for key in keys:
                    if key in item:
                        collected.append(str(item[key]))
                        break
                else:
                    return None
            return collected
    if isinstance(value, dict):
        for key in ("translations", "segments", "results", "targets"):
            nested = value.get(key)
            if isinstance(nested, list):
                return _coerce(nested)
        if isinstance(value.get("translation"), str):
            return [str(value["translation"])]
    if isinstance(value, str):
        return [value]
    return None


def chunk_segments(
    texts: list[str],
    segment_ids: list[str] | None,
    batch_size: int,
    max_input_chars: int,
) -> list[tuple[list[str], list[str] | None]]:
    """Split texts (and their IDs) into batches bounded by count and chars."""
    chunks: list[tuple[list[str], list[str] | None]] = []
    current: list[str] = []
    current_ids: list[str] = []
    current_chars = 0
    for index, text in enumerate(texts):
        cost = len(text) + 1
        if current and (len(current) >= batch_size or current_chars + cost > max_input_chars):
            chunks.append((current, list(current_ids) if segment_ids is not None else None))
            current = []
            current_ids = []
            current_chars = 0
        current.append(text)
        current_chars += cost
        if segment_ids is not None:
            current_ids.append(segment_ids[index])
    if current:
        chunks.append((current, list(current_ids) if segment_ids is not None else None))
    return chunks
