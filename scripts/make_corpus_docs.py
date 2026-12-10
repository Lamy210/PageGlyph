#!/usr/bin/env python3
"""Generate synthetic business-card / receipt / sign fixtures (no real data)."""

from __future__ import annotations

import json
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "fixtures" / "corpus-docs"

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


COMPANIES = ["株式会社サンプル", "有限会社テスト商事", "デザイン工房まる"]
NAMES = ["田中太郎", "佐藤花子", "山田次郎"]
TITLES = ["代表取締役", "営業部長", "デザイナー"]
ITEMS = [("りんご", 300), ("みかん", 450), ("パン", 280), ("牛乳", 210), ("卵 10個", 380)]


def card(rng: random.Random) -> tuple[Image.Image, dict[str, object]]:
    company, name, title = rng.choice(COMPANIES), rng.choice(NAMES), rng.choice(TITLES)
    phone = f"03-{rng.randint(1000, 9999)}-{rng.randint(1000, 9999)}"
    email_name = rng.choice(["hello", "info", "sales"])
    email = f"{email_name}@example.com"
    postal = f"〒{rng.randint(100, 999)}-{rng.randint(1000, 9999)}"
    image = Image.new("RGB", (1000, 700), (190, 190, 190))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle(
        (120, 180, 880, 540), radius=16, fill="white", outline=(120, 120, 120), width=2
    )
    draw.text((170, 220), company, font=font(38), fill=(10, 10, 10))
    draw.text((170, 300), name, font=font(44), fill=(10, 10, 10))
    draw.text((170, 365), title, font=font(28), fill=(60, 60, 60))
    draw.text((170, 430), f"TEL {phone}", font=font(26), fill=(20, 20, 20))
    draw.text((170, 465), email, font=font(26), fill=(20, 20, 20))
    draw.text((560, 465), postal, font=font(24), fill=(20, 20, 20))
    fields = {"company": company, "phone": phone, "email": email, "postal_code": postal}
    return image, fields


def receipt(rng: random.Random) -> tuple[Image.Image, dict[str, object]]:
    chosen = rng.sample(ITEMS, 3)
    subtotal = sum(price for _name, price in chosen)
    tax = round(subtotal * 0.1)
    total = subtotal + tax
    date = f"2026-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d}"
    image = Image.new("RGB", (520, 900), (200, 200, 200))
    draw = ImageDraw.Draw(image)
    draw.rectangle((60, 40, 460, 860), fill="white", outline=(150, 150, 150), width=2)
    y = 80
    draw.text((110, y), "サンプルレシート", font=font(34), fill="black")
    y += 60
    draw.text((110, y), date, font=font(26), fill="black")
    y += 70
    for name, price in chosen:
        draw.text((110, y), name, font=font(28), fill="black")
        draw.text((330, y), f"{price}", font=font(28), fill="black")
        y += 45
    y += 20
    draw.text((110, y), f"小計 {subtotal}", font=font(28), fill="black")
    y += 45
    draw.text((110, y), f"消費税 {tax}", font=font(28), fill="black")
    y += 55
    draw.text((110, y), f"合計 ¥{total}", font=font(34), fill="black")
    fields = {"total": float(total), "date": date}
    return image, fields


def sign(rng: random.Random) -> tuple[Image.Image, dict[str, object]]:
    text = rng.choice(["営業中 OPEN", "臨時休業", "入口 Entrance", "駐車場"])
    background = rng.choice([(30, 60, 160), (160, 30, 30), (20, 100, 60)])
    image = Image.new("RGB", (1000, 600), (170, 170, 170))
    draw = ImageDraw.Draw(image)
    draw.rectangle((90, 130, 910, 470), fill=background)
    draw.text((160, 250), text, font=font(64), fill="white")
    return image, {}


BUILDERS = [card, receipt, sign]
KINDS = ["business_card", "receipt", "sign"]


def build_split(name: str, count: int, seed: int) -> list[dict[str, object]]:
    rng = random.Random(seed)
    directory = OUT / name
    directory.mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, object]] = []
    for index in range(count):
        builder = BUILDERS[index % len(BUILDERS)]
        image, fields = builder(rng)
        filename = f"{name}-{index:03d}.jpg"
        image.save(directory / filename, format="JPEG", quality=88)
        rows.append(
            {
                "image": f"fixtures/corpus-docs/{name}/{filename}",
                "kind": KINDS[index % len(KINDS)],
                "fields": fields,
            }
        )
    (directory / "manifest.jsonl").write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n", encoding="utf-8"
    )
    return rows


def main() -> None:
    tuning = build_split("tuning", 12, 20261220)
    evaluation = build_split("eval", 6, 20261221)
    print(f"tuning: {len(tuning)} evaluation: {len(evaluation)} -> {OUT}")


if __name__ == "__main__":
    main()
