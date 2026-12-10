#!/usr/bin/env python3
"""Evaluate detection/CER/field extraction on common-manifest datasets.

Manifest rows (any source, converted via scripts/dataset_adapter.py):
{image, lines: [{text, polygon}], fields, text?}.  Detection recall uses
predicted-line centers inside GT polygons; CER uses grouped text when a
full reference text is present, else per-line matched text.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server" / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from eval_ocr import levenshtein, normalize  # noqa: E402

from pageglyph.config import load_settings  # noqa: E402
from pageglyph.core.fields import extract_fields  # noqa: E402
from pageglyph.core.grouping import group_lines  # noqa: E402
from pageglyph.image.io import decode_image  # noqa: E402
from pageglyph.ocr import build_ocr  # noqa: E402


def center_in_polygon(point: tuple[float, float], polygon: list[list[float]]) -> bool:
    x, y = point
    inside = False
    count = len(polygon)
    for i in range(count):
        x1, y1 = polygon[i]
        x2, y2 = polygon[(i + 1) % count]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1 + 1e-9) + x1:
            inside = not inside
    return inside


def evaluate(manifest: Path, engine, settings) -> dict[str, object]:
    rows_out: list[dict[str, object]] = []
    recalls: list[float] = []
    cer_values: list[float] = []
    total_hits = 0
    total_fields = 0
    for raw in manifest.read_text(encoding="utf-8").splitlines():
        if not raw.strip():
            continue
        item = json.loads(raw)
        image = decode_image((ROOT / item["image"]).read_bytes())
        started = time.perf_counter()
        result = engine.recognize(
            image.image, [item.get("lang", "en")], max_side=settings.ocr.max_side
        )
        elapsed = (time.perf_counter() - started) * 1000
        groups, _stats = group_lines(list(result.lines))
        hypothesis = "".join(group.text for group in groups)
        gt_lines = item.get("lines") or []
        matched = 0
        for gt in gt_lines:
            polygon = gt.get("polygon") or []
            if len(polygon) < 3:
                continue
            for line in result.lines:
                center = (line.rect.x + line.rect.width / 2, line.rect.y + line.rect.height / 2)
                if center_in_polygon(center, polygon):
                    matched += 1
                    break
        recall = matched / len(gt_lines) if gt_lines else 0.0
        recalls.append(recall)

        # Reference in row reading order: cluster GT lines whose vertical
        # centers are within half a line height, then sort rows top-to-bottom
        # and lines within a row left-to-right.  Plain (y, x) sorting puts
        # price columns before item names when their tops differ by 2px.
        def _cy(gt):
            ys = [p[1] for p in gt.get("polygon") or [[0, 0]]]
            return (min(ys) + max(ys)) / 2

        def _h(gt):
            ys = [p[1] for p in gt.get("polygon") or [[0, 0]]]
            return max(1, max(ys) - min(ys))

        rows_grouped: list[list[dict]] = []
        for gt in sorted(gt_lines, key=_cy):
            if rows_grouped and abs(_cy(gt) - _cy(rows_grouped[-1][0])) <= 0.5 * _h(gt):
                rows_grouped[-1].append(gt)
            else:
                rows_grouped.append([gt])
        ordered_gt = [
            gt
            for row_group in rows_grouped
            for gt in sorted(
                row_group, key=lambda g: min(p[0] for p in g.get("polygon") or [[0, 0]])
            )
        ]
        reference = item.get("text") or " ".join(str(gt.get("text", "")) for gt in ordered_gt)
        cer = (
            levenshtein(normalize(hypothesis), normalize(reference))
            / max(1, len(normalize(reference)))
            if reference
            else 0.0
        )
        cer_values.append(cer)
        fields = extract_fields(result.lines)
        field_hits: dict[str, bool] = {}
        for key, expected in (item.get("fields") or {}).items():
            if key == "menu_items":
                continue
            actual = fields.get(key, {}).get("value")
            ok = (
                actual is not None and abs(float(actual) - float(expected)) < 0.01
                if isinstance(expected, (int, float))
                else str(actual) == str(expected)
            )
            field_hits[key] = bool(ok)
            total_fields += 1
            total_hits += int(bool(ok))
        rows_out.append(
            {
                "image": item["image"],
                "detection_recall": round(recall, 4),
                "cer": round(cer, 4),
                "elapsed_ms": round(elapsed, 1),
                "fields": field_hits,
                "diagnostics": dict(getattr(engine, "last_diagnostics", {}) or {}),
            }
        )
    return {
        "files": len(rows_out),
        "detection_recall_mean": round(statistics.mean(recalls), 4) if recalls else 0.0,
        "cer_mean": round(statistics.mean(cer_values), 4) if cer_values else 0.0,
        "field_accuracy": round(total_hits / total_fields, 4) if total_fields else None,
        "fields_considered": total_fields,
        "rows": rows_out,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--provider", default="rapidocr")
    parser.add_argument("--out", default=None)
    args = parser.parse_args()
    settings = load_settings()
    settings.ocr.provider = args.provider
    engine = build_ocr(settings.ocr)
    summary = evaluate(Path(args.manifest), engine, settings)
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
