"""Prompt construction for local translation models."""

from __future__ import annotations

import json
from dataclasses import dataclass

from pageglyph.core.lang import display_name

#: Bump when prompt wording changes; part of the translation cache identity.
PROMPT_VERSION = 1

SYSTEM_TRANSLATE = (
    "You are a professional translator for comics, images and web pages. "
    "Translate faithfully into the requested language. Preserve meaning, tone, "
    "names, numbers and punctuation. Do not explain, annotate, romanise, or add "
    "content. Output only the translation."
)

PAGE_CONTEXT_NOTE = (
    "This is one page of a comic, manga, webtoon or illustrated document. "
    "Keep names, titles, ranks, honorifics and tone consistent across all "
    "segments. Use surrounding segments to resolve ambiguous terms. Do not add "
    "explanations, notes or content that is not in the source."
)

SYSTEM_BATCH = (
    "You are a professional translator for comics, images and web pages. "
    "You receive a JSON array of text segments in reading order. Translate every "
    "segment into the requested language. Use neighbouring segments as context, "
    "but never merge, split, omit or reorder segments. Preserve names, numbers and "
    "punctuation. Return ONLY a JSON array of strings with exactly the same length "
    "and order. No markdown, no explanations."
)


@dataclass
class PromptBundle:
    system: str
    user: str


def build_batch_prompt(
    texts: list[str],
    source_lang: str,
    target_lang: str,
    *,
    context: str = "",
    glossary: dict[str, str] | None = None,
    segment_ids: list[str] | None = None,
) -> PromptBundle:
    target = display_name(target_lang)
    source = (
        display_name(source_lang)
        if source_lang and source_lang != "auto"
        else "the source language"
    )
    instructions = [f"Translate from {source} to {target}."]
    if context:
        instructions.append(f"Context (do not translate): {context[:2000]}")
    if glossary:
        pairs = "; ".join(f"{src} => {dst}" for src, dst in list(glossary.items())[:100])
        instructions.append(f"Use these term translations exactly: {pairs}")
    instructions.append("Segments:")
    if segment_ids:
        payload = json.dumps(
            [
                {"id": segment_id, "text": text}
                for segment_id, text in zip(segment_ids, texts, strict=True)
            ],
            ensure_ascii=False,
        )
        instructions.append(payload)
        instructions.append(
            'Return ONLY a JSON array of objects {"id": ..., "text": ...} with exactly '
            "the same ids, in the same order. No markdown, no explanations."
        )
        return PromptBundle(system=SYSTEM_BATCH, user="\n".join(instructions))
    payload = json.dumps(texts, ensure_ascii=False)
    instructions.append(payload)
    return PromptBundle(system=SYSTEM_BATCH, user="\n".join(instructions))


def build_single_prompt(
    text: str,
    source_lang: str,
    target_lang: str,
    *,
    context: str = "",
    glossary: dict[str, str] | None = None,
) -> PromptBundle:
    target = display_name(target_lang)
    source = (
        display_name(source_lang)
        if source_lang and source_lang != "auto"
        else "the source language"
    )
    lines = [f"Translate the following from {source} to {target}."]
    if context:
        lines.append(f"Context (do not translate): {context[:2000]}")
    if glossary:
        pairs = "; ".join(f"{src} => {dst}" for src, dst in list(glossary.items())[:100])
        lines.append(f"Use these term translations exactly: {pairs}")
    lines.append("Text:")
    lines.append(text)
    return PromptBundle(system=SYSTEM_TRANSLATE, user="\n".join(lines))


#: ImageTrans-compatible prompt keys.  These can be overridden in config.
IMAGETRANS_PROMPT_KEYS = (
    "prompt",
    "batch_prompt",
    "vision_batch_prompt",
    "prompt_with_term",
    "batch_prompt_with_term",
    "vision_batch_prompt_with_term",
    "spell_checking_prompt",
    "transliteration_prompt",
)

DEFAULT_IMAGETRANS_PROMPT = "Translate the following into {langcode}: {source}"
DEFAULT_IMAGETRANS_BATCH_PROMPT = "Translate the following into {langcode}: {source}"


#: Hy-MT3 / Hunyuan translation models are instruction-tuned with no system
#: prompt.  These prompts follow the model card (full language names, explicit
#: "only output the translation"), and batch mode uses a JSON array.
HYMT_SYSTEM = ""


def build_hymt_batch_prompt(
    texts: list[str],
    source_lang: str,
    target_lang: str,
    *,
    context: str = "",
    glossary: dict[str, str] | None = None,
    segment_ids: list[str] | None = None,
) -> PromptBundle:
    target = display_name(target_lang)
    lines: list[str] = []
    if glossary:
        lines.append("*Reference the following translations:*")
        for src, dst in list(glossary.items())[:100]:
            lines.append(f"`{src}` translates to `{dst}`")
        lines.append("")
    if segment_ids:
        lines.append(
            f"Translate the following text into {target}. The text is a JSON array of "
            'objects with "id" and "text". Translate every segment and return ONLY a '
            'JSON array of objects {"id": ..., "text": ...} with exactly the same ids '
            "and order, without any additional explanation:"
        )
        if context:
            lines.append("")
            lines.append(f"Background information (do not translate): {context[:1500]}")
        lines.append("")
        lines.append(
            json.dumps(
                [
                    {"id": segment_id, "text": text}
                    for segment_id, text in zip(segment_ids, texts, strict=True)
                ],
                ensure_ascii=False,
            )
        )
        return PromptBundle(system=HYMT_SYSTEM, user="\n".join(lines))
    lines.append(
        f"Translate the following text into {target}. The text is a JSON array of "
        "segments. Translate every segment and return ONLY a JSON array of strings "
        "with the same length and order, without any additional explanation:"
    )
    if context:
        lines.append("")
        lines.append(f"Background information (do not translate): {context[:1500]}")
    lines.append("")
    lines.append(json.dumps(texts, ensure_ascii=False))
    return PromptBundle(system=HYMT_SYSTEM, user="\n".join(lines))


def build_hymt_single_prompt(
    text: str,
    source_lang: str,
    target_lang: str,
    *,
    context: str = "",
    glossary: dict[str, str] | None = None,
) -> PromptBundle:
    target = display_name(target_lang)
    lines: list[str] = []
    if glossary:
        lines.append("*Reference the following translations:*")
        for src, dst in list(glossary.items())[:100]:
            lines.append(f"`{src}` translates to `{dst}`")
        lines.append("")
    lines.append(
        f"Translate the following text into {target}. Note that you should only "
        "output the translated result without any additional explanation:"
    )
    if context:
        lines.append("")
        lines.append(f"Background information (do not translate): {context[:1500]}")
    lines.append("")
    lines.append(text)
    return PromptBundle(system=HYMT_SYSTEM, user="\n".join(lines))


def is_hymt_model(model: str) -> bool:
    name = (model or "").lower()
    return "hy-mt" in name or "hunyuan-mt" in name or "hymt" in name
