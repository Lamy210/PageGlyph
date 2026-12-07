#!/usr/bin/env python3
"""Measure OCR character error rate on a small local manifest.

Manifest is JSONL:
    {"image": "fixtures/manga-ja.png", "text": "ground truth ...", "lang": "ja"}

Usage:
    python scripts/eval_ocr.py --manifest fixtures/ocr-eval.jsonl --provider hybrid
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server" / "src"))

from pageglyph.config import load_settings  # noqa: E402
from pageglyph.image.io import decode_image  # noqa: E402
from pageglyph.ocr import build_ocr  # noqa: E402

SPACE_RE = re.compile(r"\s+")


def normalize(text: str) -> str:
    return SPACE_RE.sub("", text).strip()


def levenshtein(left: str, right: str) -> int:
    if len(left) < len(right):
        left, right = right, left
    previous = list(range(len(right) + 1))
    for i, ch_left in enumerate(left, 1):
        current = [i]
        for j, ch_right in enumerate(right, 1):
            insert = current[j - 1] + 1
            delete = previous[j] + 1
            replace = previous[j - 1] + (ch_left != ch_right)
            current.append(min(insert, delete, replace))
        previous = current
    return previous[-1]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", default=str(ROOT / "fixtures" / "ocr-eval.jsonl"))
    parser.add_argument("--provider", default=None)
    parser.add_argument("--lang", default=None)
    parser.add_argument("--out", default=None)
    args = parser.parse_args()

    settings = load_settings()
    if args.provider:
        settings.ocr.provider = args.provider
    engine = build_ocr(settings.ocr)

    rows = []
    for line in Path(args.manifest).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        item = json.loads(line)
        image = decode_image(Path(item["image"]).read_bytes())
        lang = item.get("lang") or args.lang or "ja"
        started = time.perf_counter()
        result = engine.recognize(
            image.image,
            [lang],
            max_side=settings.ocr.max_side,
        )
        elapsed = (time.perf_counter() - started) * 1000
        hypothesis = "".join(line.text for line in result.lines)
        reference = item["text"]
        distance = levenshtein(normalize(hypothesis), normalize(reference))
        ref_len = max(1, len(normalize(reference)))
        rows.append(
            {
                "image": item["image"],
                "lang": lang,
                "engine": result.engine,
                "lines": len(result.lines),
                "ref_chars": ref_len,
                "cer": round(distance / ref_len, 4),
                "elapsed_ms": round(elapsed, 1),
                "hypothesis": hypothesis,
                "reference": reference,
            }
        )
    summary = {
        "date": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "provider": engine.name,
        "files": len(rows),
        "cer_mean": round(statistics.mean(row["cer"] for row in rows), 4) if rows else 0,
        "cer_median": round(statistics.median(row["cer"] for row in rows), 4) if rows else 0,
        "rows": rows,
    }
    text = json.dumps(summary, ensure_ascii=False, indent=2)
    print(text)
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text + "\n", encoding="utf-8")
        print(f"wrote {out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
