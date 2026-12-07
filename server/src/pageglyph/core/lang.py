"""Language code normalisation and lightweight script detection."""

from __future__ import annotations

import re

# Canonical codes used by ImageTrans and common translation APIs.
ALIASES: dict[str, str] = {
    "jp": "ja",
    "jpn": "ja",
    "japanese": "ja",
    "en-us": "en",
    "en-gb": "en",
    "eng": "en",
    "english": "en",
    "zh-cn": "zh",
    "zh-hans": "zh",
    "zh-sg": "zh",
    "chinese": "zh",
    "zh-tw": "zh-Hant",
    "zh-hk": "zh-Hant",
    "zh-hant": "zh-Hant",
    "chinese-traditional": "zh-Hant",
    "kr": "ko",
    "kor": "ko",
    "korean": "ko",
    "de-de": "de",
    "german": "de",
    "fr-fr": "fr",
    "french": "fr",
    "es-es": "es",
    "spanish": "es",
    "pt-br": "pt",
    "portuguese": "pt",
    "ru-ru": "ru",
    "russian": "ru",
    "auto": "auto",
    "": "auto",
}

NAMES: dict[str, str] = {
    "ja": "Japanese",
    "en": "English",
    "zh": "Simplified Chinese",
    "zh-Hant": "Traditional Chinese",
    "ko": "Korean",
    "fr": "French",
    "de": "German",
    "es": "Spanish",
    "pt": "Portuguese",
    "it": "Italian",
    "ru": "Russian",
    "uk": "Ukrainian",
    "ar": "Arabic",
    "hi": "Hindi",
    "th": "Thai",
    "vi": "Vietnamese",
    "id": "Indonesian",
    "ms": "Malay",
    "nl": "Dutch",
    "pl": "Polish",
    "tr": "Turkish",
    "sv": "Swedish",
    "da": "Danish",
    "fi": "Finnish",
    "no": "Norwegian",
    "cs": "Czech",
    "el": "Greek",
    "he": "Hebrew",
    "fa": "Persian",
    "bn": "Bengali",
    "ta": "Tamil",
    "tl": "Filipino",
}

_CJK_RE = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
_HANGUL_RE = re.compile(r"[\uac00-\ud7af\u1100-\u11ff]")
_HIRAGANA_RE = re.compile(r"[\u3040-\u309f]")
_KATAKANA_RE = re.compile(r"[\u30a0-\u30ff]")
_CYRILLIC_RE = re.compile(r"[\u0400-\u04ff]")
_ARABIC_RE = re.compile(r"[\u0600-\u06ff]")
_LATIN_RE = re.compile(r"[A-Za-z\u00c0-\u024f]")


def normalize(code: str | None) -> str:
    if not code:
        return "auto"
    key = code.strip().lower().replace("_", "-")
    if key in ALIASES:
        return ALIASES[key]
    if key in NAMES:
        return key
    # Keep region subtag but normalise the primary part.
    primary = key.split("-", 1)[0]
    return ALIASES.get(primary, primary)


def display_name(code: str) -> str:
    code = normalize(code)
    return NAMES.get(code, code)


def is_cjk_language(code: str) -> bool:
    return normalize(code) in {"ja", "zh", "zh-Hant", "ko"}


def is_rtl(code: str) -> bool:
    return normalize(code) in {"ar", "he", "fa", "ur"}


def detect(text: str) -> str:
    """Cheap script-based language guess; good enough for font/vertical choices.

    Returns "auto" for empty text and "unknown" for unsupported scripts.
    """
    sample = text.strip()
    if not sample:
        return "auto"
    counts = {
        "ja_kana": len(_HIRAGANA_RE.findall(sample)) + len(_KATAKANA_RE.findall(sample)),
        "cjk": len(_CJK_RE.findall(sample)),
        "hangul": len(_HANGUL_RE.findall(sample)),
        "cyrillic": len(_CYRILLIC_RE.findall(sample)),
        "arabic": len(_ARABIC_RE.findall(sample)),
        "latin": len(_LATIN_RE.findall(sample)),
    }
    total = sum(counts.values()) or 1
    if counts["ja_kana"] / total > 0.05 or (counts["cjk"] and counts["ja_kana"]):
        return "ja"
    if counts["hangul"] / total > 0.2:
        return "ko"
    if counts["cjk"] / total > 0.2:
        return "zh"
    if counts["cyrillic"] / total > 0.2:
        return "ru"
    if counts["arabic"] / total > 0.2:
        return "ar"
    if counts["latin"] / total > 0.2:
        return "en"
    return "unknown"


def ocr_languages_for(source_lang: str, configured: list[str]) -> list[str]:
    """Return OCR language hints, preferring an explicit source language."""
    lang = normalize(source_lang)
    if lang != "auto":
        if lang == "zh-Hant":
            return ["zh-Hant", "zh"]
        return [lang]
    return list(configured)
