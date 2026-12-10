"""Rule-based image-kind classification from quality profile + OCR signals.

Transparent heuristics only; low-confidence results fall back to ``unknown``
so callers keep using the generic OCR path.  No ML model is loaded.
"""

from __future__ import annotations

from statistics import median
from typing import Any

from pageglyph.core.types import TextLine
from pageglyph.image.analysis import ImageProfile

KINDS = ("business_card", "receipt", "manga", "screenshot", "sign", "document", "unknown")


def classify_image(
    profile: ImageProfile,
    lines: list[TextLine],
    fields: dict[str, Any] | None = None,
) -> dict[str, Any]:
    fields = fields or {}
    signals: list[str] = []
    usable = [line for line in lines if sum(ch.isalnum() for ch in line.text) >= 3]
    if not usable:
        return {"kind": "unknown", "confidence": 0.3, "signals": ["no_usable_text_lines"]}
    lines = usable

    vertical_ratio = sum(1 for line in lines if line.direction == "vertical") / len(lines)
    numeric_ratio = sum(1 for line in lines if any(ch.isdigit() for ch in line.text)) / len(lines)
    median_height_ratio = median(line.rect.height for line in lines) / max(1, profile.height)
    top_full_width = any(
        line.rect.y < profile.height * 0.15 and line.rect.width > profile.width * 0.75
        for line in lines
    )
    if vertical_ratio:
        signals.append(f"vertical_lines:{vertical_ratio:.2f}")
    if profile.rectangular_regions >= 3:
        signals.append(f"rectangular_regions:{profile.rectangular_regions}")

    if "total" in fields and numeric_ratio >= 0.3:
        signals.append("receipt_total_and_numeric_lines")
        return {"kind": "receipt", "confidence": 0.85, "signals": signals}
    if (
        any(key in fields for key in ("email", "phone", "company"))
        and profile.aspect >= 1.15
        and len(lines) <= 10
    ):
        signals.append("contact_fields_landscape")
        return {"kind": "business_card", "confidence": 0.8, "signals": signals}
    phone_labelled = any(
        label in line.text.lower() for line in lines for label in ("phone", "tel:", "電話")
    )
    if phone_labelled and profile.aspect >= 1.15 and len(lines) <= 10:
        signals.append("phone_label_landscape")
        return {"kind": "business_card", "confidence": 0.75, "signals": signals}
    if vertical_ratio >= 0.5 or profile.rectangular_regions >= 3:
        signals.append("vertical_or_bubble_rectangles")
        return {"kind": "manga", "confidence": 0.8, "signals": signals}
    if len(lines) <= 4 and median_height_ratio >= 0.06:
        signals.append("few_large_lines")
        return {"kind": "sign", "confidence": 0.7, "signals": signals}
    if top_full_width and len(lines) >= 4:
        signals.append("full_width_top_band")
        return {"kind": "screenshot", "confidence": 0.75, "signals": signals}
    if (
        profile.top_band_mean < 100
        and len(lines) >= 4
        and any(line.rect.y < profile.height * 0.12 for line in lines)
    ):
        signals.append("dark_top_band_with_text")
        return {"kind": "screenshot", "confidence": 0.7, "signals": signals}
    if len(lines) >= 5:
        signals.append("many_text_lines")
        return {"kind": "document", "confidence": 0.6, "signals": signals}
    signals.append("insufficient_signals")
    return {"kind": "unknown", "confidence": 0.3, "signals": signals}
