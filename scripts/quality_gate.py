#!/usr/bin/env python3
"""Deterministic quality gate: no models, no network, no copyrighted content.

This runs the parts of the pipeline that must stay stable across model changes:
line grouping, wrapping without dropped characters, glyph masking and input
identity.  It is suitable for shared CI runners where real OCR/MT is unavailable.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server" / "src"))

from PIL import Image  # noqa: E402

from pageglyph.config import ImageSettings  # noqa: E402
from pageglyph.core.grouping import group_lines  # noqa: E402
from pageglyph.core.types import Rect, TextLine  # noqa: E402
from pageglyph.image.inpaint import _glyph_mask  # noqa: E402
from pageglyph.image.io import DecodedImage  # noqa: E402
from pageglyph.image.render import _wrap_horizontal, font_for  # noqa: E402
from pageglyph.translate.base import parse_json_translations  # noqa: E402


def check_grouping() -> dict[str, Any]:
    lines = [
        TextLine(text="hello", rect=Rect(50, 50, 160, 30)),
        TextLine(text="world", rect=Rect(50, 90, 160, 30)),
        TextLine(text="other bubble", rect=Rect(460, 50, 200, 30)),
    ]
    groups, stats = group_lines(lines)
    texts = [group.text for group in groups]
    merged = any("hello" in text and "world" in text for text in texts)
    separate = any("other bubble" in text and "hello" not in text for text in texts)
    if not merged or not separate or stats.groups != 2:
        raise AssertionError(f"grouping regression: {texts}")
    return {"groups": stats.groups, "texts": texts}


def check_latin_wrap() -> dict[str, Any]:
    text = "one two three four five six seven eight nine ten"
    font = font_for(ImageSettings(), 20, cjk=False)
    lines = _wrap_horizontal(text, font, 70)
    if " ".join(lines).split() != text.split():
        raise AssertionError(f"latin wrap dropped or reordered words: {lines}")
    return {"lines": len(lines)}


def check_cjk_wrap() -> dict[str, Any]:
    text = "日本語のテキストを折り返します。句読点も保持します。"
    font = font_for(ImageSettings(), 20, cjk=True)
    lines = _wrap_horizontal(text, font, 60)
    if "".join(lines) != text:
        raise AssertionError(f"CJK wrap dropped characters: {lines}")
    return {"lines": len(lines)}


def check_glyph_mask() -> dict[str, Any]:
    import numpy as np

    region = np.full((60, 120, 3), 255, dtype=np.uint8)
    region[20:40, 50:70] = 0
    mask = _glyph_mask(region)
    if mask[30, 60] == 0 or mask[2, 2] != 0:
        raise AssertionError("glyph mask selected background or missed text")
    return {"glyph_pixels": int((mask > 0).sum())}


def check_two_columns() -> dict[str, Any]:
    lines: list[TextLine] = []
    for index, text in enumerate(("left one", "left two", "left three")):
        lines.append(TextLine(text=text, rect=Rect(60, 150 + index * 40, 300, 30)))
    for index, text in enumerate(("right one", "right two", "right three")):
        lines.append(TextLine(text=text, rect=Rect(600, 150 + index * 40, 300, 30)))
    groups, stats = group_lines(lines)
    if stats.groups != 2:
        raise AssertionError(f"two-column grouping merged columns: {[g.text for g in groups]}")
    combined = [group.text for group in groups]
    if not any("left" in text and "right" not in text for text in combined):
        raise AssertionError(f"left column lost: {combined}")
    if not any("right" in text and "left" not in text for text in combined):
        raise AssertionError(f"right column lost: {combined}")
    return {"groups": stats.groups}


def check_content_identity() -> dict[str, Any]:
    def page(color: str) -> DecodedImage:
        return DecodedImage(
            image=Image.new("RGB", (32, 32), color),
            raw=b"",
            media_type="image/png",
            width=32,
            height=32,
        )

    first = page("white")
    same = page("white")
    different = page("black")
    if first.content_digest != same.content_digest:
        raise AssertionError("identical pixels produced different cache identities")
    if first.content_digest == different.content_digest:
        raise AssertionError("different pixels produced the same cache identity")
    return {"digest": first.content_digest[:12]}


def check_segment_contract() -> dict[str, Any]:
    try:
        parse_json_translations('["a", "b", "c"]', 2)
    except ValueError:
        return {"extra_segments": "rejected"}
    raise AssertionError("over-long translation batch was accepted")


def check_manifest() -> dict[str, Any]:
    path = ROOT / "fixtures" / "benchmark-manifest.json"
    if not path.is_file():
        return {"manifest": "missing"}
    data = json.loads(path.read_text(encoding="utf-8"))
    splits = data.get("splits", {})
    tuning = set(splits.get("tuning", []))
    evaluation = set(splits.get("evaluation", []))
    overlap = tuning & evaluation
    if overlap:
        raise AssertionError(f"tuning and evaluation share documents: {sorted(overlap)}")
    missing = [
        name for name in sorted(tuning | evaluation) if not (ROOT / "fixtures" / name).is_file()
    ]
    if missing:
        raise AssertionError(f"manifest references missing fixtures: {missing}")
    return {"tuning": len(tuning), "evaluation": len(evaluation)}


CHECKS: dict[str, Callable[[], dict[str, Any]]] = {
    "grouping": check_grouping,
    "two_columns": check_two_columns,
    "latin_wrap": check_latin_wrap,
    "cjk_wrap": check_cjk_wrap,
    "glyph_mask": check_glyph_mask,
    "content_identity": check_content_identity,
    "segment_contract": check_segment_contract,
    "manifest": check_manifest,
}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--out", default=None)
    args = parser.parse_args()

    results: list[dict[str, Any]] = []
    ok = True
    for name, check in CHECKS.items():
        try:
            detail = check()
        except Exception as exc:
            ok = False
            results.append({"name": name, "ok": False, "error": str(exc)})
        else:
            results.append({"name": name, "ok": True, "detail": detail})

    payload = {"ok": ok, "checks": results}
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text + "\n", encoding="utf-8")
    print(text if args.json or not ok else "quality gate: ok")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
