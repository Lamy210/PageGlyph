#!/usr/bin/env python3
"""Evaluate image classification and field extraction on synthetic corpora.

Runs OCR (hybrid), the image profile and rule-based classification/extraction,
then reports Macro F1 per kind and field exact-match rates.  Manifests:
fixtures/corpus/{tuning,eval}/manifest.jsonl (layout labels) and
fixtures/corpus-docs/{tuning,eval}/manifest.jsonl (kind + GT fields).
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server" / "src"))

from pageglyph.config import load_settings  # noqa: E402
from pageglyph.core.classify import KINDS, classify_image  # noqa: E402
from pageglyph.core.fields import extract_fields  # noqa: E402
from pageglyph.image.analysis import analyze_image  # noqa: E402
from pageglyph.image.io import decode_image  # noqa: E402
from pageglyph.ocr import build_ocr  # noqa: E402

LAYOUT_KIND = {
    "manga_page": "manga",
    "vertical_page": "manga",
    "screenshot_page": "screenshot",
    "two_column_page": "document",
}


def evaluate(manifests: list[Path], engine, settings) -> dict[str, object]:
    rows: list[dict[str, object]] = []
    for manifest in manifests:
        for line in manifest.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            item = json.loads(line)
            expected = item.get("kind") or LAYOUT_KIND.get(item.get("layout", ""), "unknown")
            image = decode_image((ROOT / item["image"]).read_bytes())
            started = time.perf_counter()
            result = engine.recognize(image.image, ["ja"], max_side=settings.ocr.max_side)
            elapsed = (time.perf_counter() - started) * 1000
            profile = analyze_image(image.image)
            fields = extract_fields(result.lines)
            predicted = classify_image(profile, result.lines, fields)
            field_results: dict[str, bool] = {}
            for key, expected_value in (item.get("fields") or {}).items():
                actual = fields.get(key, {}).get("value")
                if isinstance(expected_value, float):
                    field_results[key] = (
                        actual is not None and abs(float(actual) - expected_value) < 0.01
                    )
                else:
                    field_results[key] = str(actual) == str(expected_value)
            rows.append(
                {
                    "image": item["image"],
                    "expected": expected,
                    "predicted": predicted["kind"],
                    "confidence": predicted["confidence"],
                    "elapsed_ms": round(elapsed, 1),
                    "fields": field_results,
                }
            )
    per_kind: dict[str, dict[str, float]] = {}
    for kind in KINDS:
        tp = sum(1 for r in rows if r["expected"] == kind and r["predicted"] == kind)
        fp = sum(1 for r in rows if r["expected"] != kind and r["predicted"] == kind)
        fn = sum(1 for r in rows if r["expected"] == kind and r["predicted"] != kind)
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        per_kind[kind] = {
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1": round(f1, 4),
            "support": sum(1 for r in rows if r["expected"] == kind),
        }
    supported = [v for v in per_kind.values() if v["support"] > 0]
    macro_f1 = sum(v["f1"] for v in supported) / len(supported) if supported else 0.0
    field_totals: dict[str, list[bool]] = defaultdict(list)
    for row in rows:
        for key, ok in row["fields"].items():  # type: ignore[attr-defined]
            field_totals[key].append(bool(ok))
    return {
        "files": len(rows),
        "macro_f1": round(macro_f1, 4),
        "per_kind": per_kind,
        "field_accuracy": {
            key: round(sum(values) / len(values), 4) for key, values in sorted(field_totals.items())
        },
        "rows": rows,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--provider", default="hybrid")
    parser.add_argument("--out", default=None)
    args = parser.parse_args()
    settings = load_settings()
    settings.ocr.provider = args.provider
    engine = build_ocr(settings.ocr)
    manifests = [
        ROOT / "fixtures/corpus/tuning/manifest.jsonl",
        ROOT / "fixtures/corpus/eval/manifest.jsonl",
        ROOT / "fixtures/corpus-docs/tuning/manifest.jsonl",
        ROOT / "fixtures/corpus-docs/eval/manifest.jsonl",
    ]
    summary = evaluate(manifests, engine, settings)
    summary["provider"] = engine.name
    summary["date"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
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
