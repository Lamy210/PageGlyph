"""Rule-based structured field extraction from OCR lines (business cards,
receipts).  Only values actually present in the OCR text are returned; missing
fields are omitted rather than guessed.
"""

from __future__ import annotations

import re
from typing import Any

from pageglyph.core.types import TextLine

EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PHONE_RE = re.compile(r"(?:\+?\d[\d\s().-]{7,}\d)")
POSTAL_RE = re.compile(r"(?<![\d-])(?:〒\s*)?\d{3}-\d{4}(?![\d-])")
AMOUNT_RE = re.compile(
    r"(?:¥|￥|JPY|\$)?\s*([\d][\d.,]*\d(?:[.,]\d{2})?)\s*(?:円|yen)?", re.IGNORECASE
)
DATE_RE = re.compile(
    r"\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{4}年\d{1,2}月\d{1,2}日|\d{1,2}\.\d{1,2}\.\d{4}|\d{1,2}[-/]\d{1,2}[-/]\d{2,4}"
)

_TOTAL_HINTS = ("合計", "total", "amount due", "お支払い", "請求金額")
_COMPANY_HINTS = ("株式会社", "有限会社", "合同会社", "工房", "company", "inc.", "ltd.", "gmbh")


def _amount(value: str) -> float | None:
    cleaned = value.strip().replace(" ", "")
    # Decimal comma (54,50) vs thousands separators (12,340).
    if re.fullmatch(r"\d+,\d{2}", cleaned):
        cleaned = cleaned.replace(",", ".")
    cleaned = cleaned.replace(",", "")
    try:
        return float(cleaned)
    except ValueError:
        return None


def extract_fields(lines: list[TextLine]) -> dict[str, Any]:
    """Extract contact/amount/date fields with source-line provenance."""
    fields: dict[str, Any] = {}

    def put(key: str, value: Any, line: TextLine) -> None:
        fields.setdefault(
            key,
            {
                "value": value,
                "text": line.text,
                "confidence": round(float(line.score), 4),
                "geometry": line.rect.to_dict(),
            },
        )

    for line in lines:
        text = line.text
        email = EMAIL_RE.search(text)
        if email:
            put("email", email.group(0), line)
        postal = POSTAL_RE.search(text)
        if postal and "postal_code" not in fields:
            put("postal_code", postal.group(0).replace(" ", ""), line)
        lowered = text.lower()
        if any(hint in lowered or hint in text for hint in _TOTAL_HINTS):
            amounts = [m for m in AMOUNT_RE.finditer(text) if _amount(m.group(1)) is not None]
            if amounts:
                put("total", _amount(amounts[-1].group(1)), line)
            else:
                # Same-row amount in a neighbouring OCR line (tables split
                # label and value into separate detections).  Prefer the
                # tallest candidate: totals are usually printed bold/large.
                best: tuple[int, float, TextLine] | None = None
                for other in lines:
                    if other is line:
                        continue
                    overlap = min(line.rect.bottom, other.rect.bottom) - max(
                        line.rect.y, other.rect.y
                    )
                    if overlap < 0.5 * min(line.rect.height, other.rect.height):
                        continue
                    for match in AMOUNT_RE.finditer(other.text):
                        value = _amount(match.group(1))
                        if value is not None and (best is None or other.rect.height > best[0]):
                            best = (other.rect.height, value, other)
                if best is not None:
                    put("total", best[1], best[2])
        if any(hint in lowered or hint in text for hint in _COMPANY_HINTS):
            put("company", text.strip(), line)
        date = DATE_RE.search(text)
        if date:
            put("date", date.group(0), line)

    for line in lines:
        phone = PHONE_RE.search(line.text)
        if phone:
            digits = re.sub(r"\D", "", phone.group(0))
            if 10 <= len(digits) <= 15:
                put("phone", phone.group(0).strip(), line)
                break
    return fields
