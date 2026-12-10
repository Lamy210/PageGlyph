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


def region_metrics(lines, boxes, order) -> dict[str, float]:
    """Region-level detection and reading-order metrics against GT boxes.

    A predicted line belongs to a GT box when at least half of the line's area
    lies inside the box.  Recall is the fraction of GT boxes containing a
    line; precision is the fraction of predicted lines inside any GT box.
    Reading-order accuracy is pairwise over GT boxes matched in predicted
    sequence order.
    """

    def contains(box, line) -> bool:
        bx, by, bw, bh = box
        rect = line.rect
        ix = max(0, min(bx + bw, rect.right) - max(bx, rect.x))
        iy = max(0, min(by + bh, rect.bottom) - max(by, rect.y))
        area = max(1, rect.width * rect.height)
        return (ix * iy) / area >= 0.5

    matched_sequence: list[int] = []
    inside = 0
    for line in lines:
        hit = next((i for i, box in enumerate(boxes) if contains(box, line)), None)
        if hit is not None:
            inside += 1
            if hit not in matched_sequence:
                matched_sequence.append(hit)
    recall = len(matched_sequence) / len(boxes) if boxes else 0.0
    precision = inside / len(lines) if lines else 0.0
    accuracy = 1.0
    if order and len(matched_sequence) > 1:
        correct = 0
        total = 0
        positions = {box_id: idx for idx, box_id in enumerate(order)}
        sequence = [b for b in matched_sequence if b in positions]
        for i in range(len(sequence)):
            for j in range(i + 1, len(sequence)):
                total += 1
                if positions[sequence[i]] < positions[sequence[j]]:
                    correct += 1
        accuracy = correct / total if total else 1.0
    return {
        "detection_recall": round(recall, 4),
        "detection_precision": round(precision, 4),
        "reading_order_accuracy": round(accuracy, 4),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", default=str(ROOT / "fixtures" / "ocr-eval.jsonl"))
    parser.add_argument("--provider", default=None)
    parser.add_argument("--lang", default=None)
    parser.add_argument("--out", default=None)
    parser.add_argument(
        "--no-group",
        action="store_true",
        help="score raw engine lines instead of grouped reading order",
    )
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
        ordered_lines = result.lines
        hypothesis = "".join(line.text for line in result.lines)
        if not args.no_group and settings.ocr.group_lines:
            from pageglyph.core.grouping import group_lines

            groups, _stats = group_lines(list(result.lines))
            ordered_lines = [line for group in groups for line in group.lines]
            hypothesis = "".join(group.text for group in groups)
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
                **(
                    region_metrics(ordered_lines, item["boxes"], item.get("order") or [])
                    if item.get("boxes")
                    else {}
                ),
            }
        )
    summary = {
        "date": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "provider": engine.name,
        "files": len(rows),
        "cer_mean": round(statistics.mean(row["cer"] for row in rows), 4) if rows else 0,
        "cer_median": round(statistics.median(row["cer"] for row in rows), 4) if rows else 0,
        **{
            key: round(statistics.mean(row[key] for row in rows if key in row), 4)
            for key in ("detection_recall", "detection_precision", "reading_order_accuracy")
            if any(key in row for row in rows)
        },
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
