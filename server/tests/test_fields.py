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


def test_classify_receipt_and_card():
    from PIL import Image

    from pageglyph.core.classify import classify_image
    from pageglyph.image.analysis import analyze_image

    receipt_lines = [line("合計 ¥1,234", 0), line("2026-12-10", 30)]
    receipt_fields = extract_fields(receipt_lines)
    profile = analyze_image(Image.new("RGB", (520, 900), "white"))
    assert classify_image(profile, receipt_lines, receipt_fields)["kind"] == "receipt"

    card_lines = [line("株式会社テスト", 0), line("TEL 03-1111-2222", 30)]
    card_fields = extract_fields(card_lines)
    wide = analyze_image(Image.new("RGB", (1000, 600), "white"))
    assert classify_image(wide, card_lines, card_fields)["kind"] == "business_card"


def test_classify_unknown_without_text():
    from PIL import Image

    from pageglyph.core.classify import classify_image
    from pageglyph.image.analysis import analyze_image

    profile = analyze_image(Image.new("RGB", (400, 400), "white"))
    assert classify_image(profile, [])["kind"] == "unknown"


def test_company_hint_is_case_insensitive_and_postal_ignores_phone():
    lines = [
        line("C. M. WILSON & CO. PTY. LTD.", 0),
        line("TEL 03-2556-5751", 30),
        line("〒669-5814", 60),
    ]

    fields = extract_fields(lines)

    assert fields["company"]["value"] == "C. M. WILSON & CO. PTY. LTD."
    assert fields["postal_code"]["value"] == "〒669-5814"
    assert fields["phone"]["value"] == "03-2556-5751"


def test_european_dot_date_and_total():
    fields = extract_fields(
        [
            line("30.07.2007/13:29:17", 0),
            line("Total : CHF 54.50", 30),
        ]
    )
    assert fields["date"]["value"] == "30.07.2007"
    assert fields["total"]["value"] == 54.5


def test_total_from_same_row_bold_amount():
    lines = [
        line("Total :", 100),
        TextLine(text="54.50", rect=Rect(400, 96, 120, 44), score=0.95),
        line("Incl. 7.6% MwSt 3.85", 160),
    ]
    # Fix rects: hint line height 24 at y100 via line(); amount line taller.
    fields = extract_fields(lines)
    assert fields["total"]["value"] == 54.5


def test_decimal_comma_amount():
    fields = extract_fields([line("合計 12,50", 0)])
    assert fields["total"]["value"] == 12.5
