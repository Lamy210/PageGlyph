#!/usr/bin/env python3
"""Regenerate extension icons (Apache-2.0, generated artwork)."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "extension" / "icons"

FONT_CANDIDATES = [
    "/System/Library/Fonts/AquaKana.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
]


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for size in (16, 32, 48, 128):
        image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle(
            (0, 0, size - 1, size - 1), radius=max(2, size // 5), fill=(47, 111, 94, 255)
        )
        font = None
        for path in FONT_CANDIDATES:
            if Path(path).is_file():
                font = ImageFont.truetype(path, int(size * 0.68))
                break
        if font:
            bbox = draw.textbbox((0, 0), "文", font=font)
            width, height = bbox[2] - bbox[0], bbox[3] - bbox[1]
            draw.text(
                ((size - width) / 2 - bbox[0], (size - height) / 2 - bbox[1]),
                "文",
                font=font,
                fill=(255, 255, 255, 255),
            )
        image.save(OUT / f"icon{size}.png")
    print(f"wrote icons to {OUT}")


if __name__ == "__main__":
    main()
