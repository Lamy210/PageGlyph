from __future__ import annotations

from pageglyph.core.fields import extract_fields
from pageglyph.core.types import Rect, TextLine


def line(text: str, y: int = 0) -> TextLine:
    return TextLine(text=text, rect=Rect(10, y, 300, 24), score=0.91)


def test_extracts_receipt_fields_without_guessing():
    lines = [
        line("株式会社サンプル商店", 0),
        line("〒100-0001 東京都千代田区1-1", 30),
        line("TEL 03-1234-5678", 60),
        line("mail: hello@example.com", 90),
        line("2026-12-10", 120),
        line("合計 ¥12,340", 150),
    ]

    fields = extract_fields(lines)

    assert fields["company"]["value"] == "株式会社サンプル商店"
    assert fields["postal_code"]["value"] == "〒100-0001"
    assert fields["email"]["value"] == "hello@example.com"
    assert fields["total"]["value"] == 12340.0
    assert fields["date"]["value"] == "2026-12-10"
    assert fields["phone"]["value"] == "03-1234-5678"
    assert fields["email"]["confidence"] == 0.91


def test_missing_fields_are_omitted():
    fields = extract_fields([line("ただの文章です。")])

    assert fields == {}
