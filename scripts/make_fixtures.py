#!/usr/bin/env python3
"""Generate deterministic, copyright-free translation fixtures.

The fixtures are synthetic panels with speech bubbles; they contain names of
fruit and simple sentences only, so they can live in the public repository.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "fixtures"

FONT_CANDIDATES = [
    "/System/Library/Fonts/AquaKana.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]


def font(size: int) -> ImageFont.ImageFont:
    for path in FONT_CANDIDATES:
        if Path(path).is_file():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default(size=size)


def bubble(
    draw: ImageDraw.ImageDraw, box: tuple[int, int, int, int], text: str, *, vertical=False
) -> None:
    draw.rounded_rectangle(box, radius=24, fill="white", outline=(30, 30, 30), width=3)
    x1, y1, x2, _y2 = box
    f = font(30 if not vertical else 28)
    if vertical:
        x = x2 - 34
        y = y1 + 22
        for char in text:
            draw.text((x, y), char, font=f, fill="black")
            y += 32
        return
    max_width = x2 - x1 - 40
    lines: list[str] = []
    if " " in text:
        words = text.split()
        current = ""
        for word in words:
            candidate = f"{current} {word}".strip()
            if draw.textlength(candidate, font=f) > max_width:
                lines.append(current)
                current = word
            else:
                current = candidate
        if current:
            lines.append(current)
    else:
        current = ""
        for char in text:
            if draw.textlength(current + char, font=f) > max_width and current:
                lines.append(current)
                current = char
            else:
                current += char
        if current:
            lines.append(current)
    y = y1 + 24
    for line in lines:
        draw.text((x1 + 20, y), line, font=f, fill="black")
        y += 36


def manga_page() -> Image.Image:
    image = Image.new("RGB", (900, 1300), (238, 235, 226))
    draw = ImageDraw.Draw(image)
    draw.rectangle((20, 20, 880, 1280), outline=(20, 20, 20), width=4)
    draw.line((450, 20, 450, 650), fill=(20, 20, 20), width=4)
    bubble(draw, (60, 60, 410, 260), "こんにちは。今日はいい天気ですね。")
    bubble(draw, (490, 80, 840, 300), "はい、散歩に行きましょう。")
    bubble(draw, (60, 320, 410, 610), "駅の近くに新しいカフェができました。")
    bubble(draw, (490, 350, 840, 620), "コーヒーとケーキが美味しいそうです。")
    bubble(draw, (60, 700, 410, 980), "ちょっと待ってください。")
    bubble(draw, (490, 700, 840, 980), "財布を家に忘れました。")
    draw.rectangle((60, 1030, 840, 1240), fill=(215, 225, 235), outline=(20, 20, 20), width=3)
    draw.text(
        (100, 1080), "PageGlyph test page — no copyrighted text", font=font(34), fill=(20, 30, 50)
    )
    draw.text(
        (100, 1140), "Synthetic fixture for OCR and layout tests", font=font(24), fill=(20, 30, 50)
    )
    return image


def vertical_page() -> Image.Image:
    image = Image.new("RGB", (700, 1000), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle((30, 30, 670, 970), outline=(0, 0, 0), width=4)
    bubble(draw, (80, 70, 320, 560), "日本語の縦書きです", vertical=True)
    bubble(draw, (370, 90, 600, 500), "右から左へ読みます", vertical=True)
    bubble(draw, (80, 640, 620, 900), "これはテスト用の画像です")
    return image


def screenshot() -> Image.Image:
    image = Image.new("RGB", (1000, 700), (250, 250, 250))
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 1000, 70), fill=(35, 45, 60))
    draw.text((24, 20), "PageGlyph Screenshot Fixture", font=font(26), fill="white")
    draw.text((40, 120), "設定", font=font(40), fill=(10, 10, 10))
    draw.text((40, 200), "翻訳先の言語を選択してください。", font=font(28), fill=(30, 30, 30))
    draw.text(
        (40, 260),
        "画像とページのテキストをローカルで処理します。",
        font=font(28),
        fill=(30, 30, 30),
    )
    draw.rectangle((40, 340, 960, 600), fill=(235, 240, 245), outline=(200, 205, 210), width=2)
    draw.text(
        (70, 380),
        "Hello, this is an English paragraph for mixed-language tests.",
        font=font(28),
        fill=(20, 20, 20),
    )
    draw.text(
        (70, 440),
        "It should remain English when translating to English.",
        font=font(28),
        fill=(20, 20, 20),
    )
    draw.text((70, 520), "数字: 1234 / 記号: @#%&", font=font(28), fill=(20, 20, 20))
    return image


def two_column_page() -> Image.Image:
    image = Image.new("RGB", (1000, 800), "white")
    draw = ImageDraw.Draw(image)
    draw.text((60, 40), "Two-column layout fixture", font=font(34), fill=(10, 10, 10))
    draw.line((500, 100, 500, 740), fill=(210, 210, 210), width=2)
    left = [
        "左側の段の文章です。",
        "列は独立して読みます。",
        "行間は一定に保ちます。",
        "右の段と混ざりません。",
        "これは配置の試験です。",
    ]
    right = [
        "右側の段の文章です。",
        "左から右へ読みます。",
        "段組みの境界を保ちます。",
        "翻訳単位を分けます。",
        "レイアウトの確認用です。",
    ]
    for index, text in enumerate(left):
        draw.text((60, 140 + index * 90), text, font=font(28), fill=(20, 20, 20))
    for index, text in enumerate(right):
        draw.text((560, 140 + index * 90), text, font=font(28), fill=(20, 20, 20))
    return image


def ruby_page() -> Image.Image:
    image = Image.new("RGB", (900, 500), "white")
    draw = ImageDraw.Draw(image)
    draw.text((60, 60), "Ruby annotation fixture", font=font(30), fill=(10, 10, 10))
    draw.text((60, 180), "日本語の文章にルビを付けます。", font=font(36), fill=(20, 20, 20))
    # Small kana-like annotations above the base text.
    for offset, mark in ((0, "に"), (72, "ほ"), (144, "ん"), (216, "ご")):
        draw.text((60 + offset, 152), mark, font=font(14), fill=(90, 90, 90))
    draw.text((60, 280), "ふりがなは本文と分けて扱います。", font=font(30), fill=(20, 20, 20))
    draw.text((60, 360), "注釈と本文の対応を確認します。", font=font(28), fill=(20, 20, 20))
    return image


def eval_manga_page() -> Image.Image:
    image = Image.new("RGB", (900, 1300), (240, 238, 230))
    draw = ImageDraw.Draw(image)
    draw.rectangle((20, 20, 880, 1280), outline=(20, 20, 20), width=4)
    draw.line((450, 20, 450, 650), fill=(20, 20, 20), width=4)
    bubble(draw, (60, 60, 410, 260), "おはようございます。")
    bubble(draw, (490, 80, 840, 300), "今日は図書館へ行きます。")
    bubble(draw, (60, 320, 410, 610), "新しい本を借りました。")
    bubble(draw, (490, 350, 840, 620), "一緒に読みましょう。")
    bubble(draw, (60, 700, 410, 980), "静かな場所で読みます。")
    bubble(draw, (490, 700, 840, 980), "また明日会いましょう。")
    draw.text(
        (100, 1080),
        "Held-out evaluation fixture — synthetic text",
        font=font(28),
        fill=(20, 30, 50),
    )
    return image


def eval_vertical_page() -> Image.Image:
    image = Image.new("RGB", (700, 1000), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle((30, 30, 670, 970), outline=(0, 0, 0), width=4)
    bubble(draw, (80, 70, 320, 560), "縦書きの評価用画像", vertical=True)
    bubble(draw, (370, 90, 600, 500), "右から左へ読みます", vertical=True)
    bubble(draw, (80, 640, 620, 900), "独立した評価データです")
    return image


def eval_screenshot() -> Image.Image:
    image = Image.new("RGB", (1000, 700), (248, 249, 250))
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 1000, 70), fill=(45, 55, 70))
    draw.text((24, 20), "Evaluation Fixture", font=font(26), fill="white")
    draw.text((40, 120), "評価用の画面", font=font(38), fill=(10, 10, 10))
    draw.text((40, 200), "この画像は評価専用です。", font=font(28), fill=(30, 30, 30))
    draw.text((40, 260), "学習用の画像とは共有しません。", font=font(28), fill=(30, 30, 30))
    draw.text(
        (40, 360),
        "A held-out English line for mixed-language evaluation.",
        font=font(28),
        fill=(20, 20, 20),
    )
    draw.text((40, 440), "Numbers 5678 and symbols $%&", font=font(28), fill=(20, 20, 20))
    return image


def main() -> None:
    FIXTURES.mkdir(exist_ok=True)
    manga = manga_page()
    manga.save(FIXTURES / "manga-ja.png")
    manga.resize((450, 650), Image.Resampling.LANCZOS).save(FIXTURES / "manga-ja-lowres.png")
    vertical_page().save(FIXTURES / "vertical-ja.png")
    screenshot().save(FIXTURES / "screenshot-mixed.png")
    two_column_page().save(FIXTURES / "two-column-ja.png")
    ruby_page().save(FIXTURES / "ruby-ja.png")

    evaluation = FIXTURES / "eval"
    evaluation.mkdir(exist_ok=True)
    eval_manga_page().save(evaluation / "manga-ja-eval.png")
    eval_vertical_page().save(evaluation / "vertical-ja-eval.png")
    eval_screenshot().save(evaluation / "screenshot-mixed-eval.png")
    print(f"wrote fixtures to {FIXTURES} (tuning) and {evaluation} (held-out)")


if __name__ == "__main__":
    main()
