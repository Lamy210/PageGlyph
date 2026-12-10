#!/usr/bin/env python3
"""Generate a deterministic synthetic OCR corpus (tuning + held-out eval).

Variants cycle through manga bubbles, vertical columns, screenshots and
two-column layouts with seeded sentence templates.  No copyrighted content.
Outputs JPEGs plus a JSONL manifest (image, lang, grouped reading-order text)
under fixtures/corpus/{tuning,eval}/.
"""

from __future__ import annotations

import json
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "fixtures" / "corpus"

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


JP = [
    "今日はいい天気です。",
    "散歩に行きましょう。",
    "新しいカフェができました。",
    "コーヒーが美味しいです。",
    "駅の近くに図書館があります。",
    "静かな場所で本を読みます。",
    "明日は早く起きます。",
    "電車が少し遅れています。",
    "夕方に友達と会います。",
    "この本はとても面白いです。",
    "掃除をして部屋を整えます。",
    "買い物リストを確認します。",
    "山の上から景色を見ます。",
    "川の音が聞こえます。",
    "新しい靴を買いました。",
    "週末に映画を見ます。",
    "朝ごはんを食べました。",
    "手紙を書いて郵便局へ行きます。",
    "花が咲いて春になりました。",
    "星がきれいな夜です。",
]
EN = [
    "The weather is fine today.",
    "Let us go for a walk.",
    "A new cafe opened nearby.",
    "The coffee tastes good.",
    "There is a library near the station.",
    "I read a book in a quiet place.",
    "I will get up early tomorrow.",
    "The train is a little late.",
    "I will meet a friend in the evening.",
    "This book is very interesting.",
    "Numbers 1234 and 5678 appear here.",
    "Please check the shipping address.",
]

BACKGROUNDS = [(255, 255, 255), (250, 248, 240), (238, 235, 226), (245, 245, 250)]


def wrap(draw: ImageDraw.ImageDraw, text: str, f: ImageFont.ImageFont, width: int) -> list[str]:
    lines: list[str] = []
    current = ""
    if " " in text:
        for word in text.split():
            candidate = f"{current} {word}".strip()
            if draw.textlength(candidate, font=f) > width and current:
                lines.append(current)
                current = word
            else:
                current = candidate
    else:
        for char in text:
            if draw.textlength(current + char, font=f) > width and current:
                lines.append(current)
                current = char
            else:
                current += char
    if current:
        lines.append(current)
    return lines


def draw_bubble(draw, box, text: str, *, vertical: bool = False) -> None:
    draw.rounded_rectangle(box, radius=20, fill="white", outline=(30, 30, 30), width=3)
    x1, y1, x2, _y2 = box
    f = font(28)
    if vertical:
        x = x2 - 34
        y = y1 + 20
        for char in text:
            draw.text((x, y), char, font=f, fill="black")
            y += 32
        return
    y = y1 + 22
    for line in wrap(draw, text, f, x2 - x1 - 40):
        draw.text((x1 + 20, y), line, font=f, fill="black")
        y += 34


def manga_page(rng: random.Random) -> tuple[Image.Image, str, str, list[list[int]]]:
    texts = rng.sample(JP, 4)
    image = Image.new("RGB", (900, 1100), rng.choice(BACKGROUNDS))
    draw = ImageDraw.Draw(image)
    draw.rectangle((20, 20, 880, 1080), outline=(20, 20, 20), width=4)
    boxes = [(60, 60, 410, 280), (490, 80, 840, 300), (60, 340, 410, 600), (490, 380, 840, 640)]
    for box, text in zip(boxes, texts, strict=True):
        draw_bubble(draw, box, text)
    # Grouped reading order is column-wise left-to-right (product spec):
    # left column top-to-bottom, then right column.
    groups = [[60, 60, 350, 220], [60, 340, 350, 260], [490, 80, 350, 220], [490, 380, 350, 260]]
    return image, texts[0] + texts[2] + texts[1] + texts[3], "ja", groups


def vertical_page(rng: random.Random) -> tuple[Image.Image, str, str, list[list[int]]]:
    texts = rng.sample(JP, 3)
    image = Image.new("RGB", (700, 1000), rng.choice(BACKGROUNDS))
    draw = ImageDraw.Draw(image)
    draw.rectangle((30, 30, 670, 970), outline=(0, 0, 0), width=4)
    draw_bubble(draw, (80, 70, 320, 560), texts[0], vertical=True)
    draw_bubble(draw, (370, 90, 600, 500), texts[1], vertical=True)
    draw_bubble(draw, (80, 640, 620, 900), texts[2])
    # Japanese vertical reading order: right column first.
    groups = [[370, 90, 230, 410], [80, 70, 240, 490], [80, 640, 540, 260]]
    return image, texts[1] + texts[0] + texts[2], "ja", groups


def screenshot_page(rng: random.Random) -> tuple[Image.Image, str, str, list[list[int]]]:
    jp = rng.sample(JP, 2)
    en = rng.sample(EN, 2)
    image = Image.new("RGB", (1000, 700), rng.choice(BACKGROUNDS))
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 1000, 70), fill=(35, 45, 60))
    title = "Corpus Screenshot Fixture"
    draw.text((24, 20), title, font=font(26), fill="white")
    draw.text((40, 120), jp[0], font=font(30), fill=(10, 10, 10))
    draw.text((40, 190), jp[1], font=font(30), fill=(10, 10, 10))
    divider_y = 280
    draw.rectangle((40, divider_y, 960, divider_y + 220), outline=(200, 200, 200), width=2)
    draw.text((70, divider_y + 40), en[0], font=font(28), fill=(20, 20, 20))
    y = divider_y + 100
    for line in wrap(draw, en[1], font(28), 840):
        draw.text((70, y), line, font=font(28), fill=(20, 20, 20))
        y += 36
    reference = title + jp[0] + jp[1] + en[0] + en[1]
    groups = [[0, 0, 1000, 70], [40, 120, 700, 140], [40, divider_y, 920, 220]]
    return image, reference, "ja", groups


def two_column_page(rng: random.Random) -> tuple[Image.Image, str, str, list[list[int]]]:
    left = rng.sample(JP, 3)
    right = rng.sample(JP, 3)
    image = Image.new("RGB", (1000, 800), rng.choice(BACKGROUNDS))
    draw = ImageDraw.Draw(image)
    draw.text((60, 36), "Two column corpus fixture", font=font(32), fill=(10, 10, 10))
    draw.line((500, 100, 500, 740), fill=(210, 210, 210), width=2)
    for index, text in enumerate(left):
        draw.text((60, 140 + index * 110), text, font=font(27), fill=(20, 20, 20))
    for index, text in enumerate(right):
        draw.text((560, 140 + index * 110), text, font=font(27), fill=(20, 20, 20))
    # Horizontal columns read left column first (product spec).
    groups = [[60, 36, 480, 50], [60, 140, 430, 350], [560, 140, 430, 350]]
    return image, "Two column corpus fixture" + "".join(left) + "".join(right), "ja", groups


BUILDERS = [manga_page, vertical_page, screenshot_page, two_column_page]


def build_split(name: str, count: int, seed: int) -> list[dict[str, object]]:
    rng = random.Random(seed)
    directory = CORPUS / name
    directory.mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, object]] = []
    for index in range(count):
        builder = BUILDERS[index % len(BUILDERS)]
        image, reference, lang, groups = builder(rng)
        filename = f"{name}-{index:03d}.jpg"
        image.save(directory / filename, format="JPEG", quality=88)
        rows.append(
            {
                "image": f"fixtures/corpus/{name}/{filename}",
                "lang": lang,
                "text": reference,
                "layout": builder.__name__,
                "groups": groups,
            }
        )
    (directory / "manifest.jsonl").write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n", encoding="utf-8"
    )
    return rows


def main() -> None:
    tuning = build_split("tuning", 24, 20261210)
    evaluation = build_split("eval", 12, 20261211)
    print(f"tuning: {len(tuning)} evaluation: {len(evaluation)} -> {CORPUS}")


if __name__ == "__main__":
    main()
