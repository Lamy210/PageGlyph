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
AMOUNT_RE = re.compile(r"(?:¥|￥|JPY|\$)?\s*([\d,]{2,}(?:\.\d{2})?)\s*(?:円|yen)?", re.IGNORECASE)
DATE_RE = re.compile(
    r"\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{4}年\d{1,2}月\d{1,2}日|\d{1,2}[-/]\d{1,2}[-/]\d{2,4}"
)

_TOTAL_HINTS = ("合計", "total", "amount due", "お支払い", "請求金額")
_COMPANY_HINTS = ("株式会社", "有限会社", "合同会社", "工房", "company", "inc.", "ltd.", "gmbh")


def _amount(value: str) -> float | None:
    try:
        return float(value.replace(",", ""))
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
        if any(hint in lowered or hint in text for hint in _COMPANY_HINTS):
            put("company", text.strip(), line)
        date = DATE_RE.search(text)
        if date:
            put("date", date.group(0), line)

    phone_text = "\n".join(line.text for line in lines)
    phone = PHONE_RE.search(phone_text)
    if phone:
        digits = re.sub(r"\D", "", phone.group(0))
        if 10 <= len(digits) <= 15:
            owner = next(line for line in lines if phone.group(0).split()[0][:4] in line.text)
            put("phone", phone.group(0).strip(), owner)
    return fields
