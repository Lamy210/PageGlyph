#!/usr/bin/env python3
"""Dataset adapters producing the common evaluation manifest schema.

Common row: {image, source, license, split, lang, lines: [{text, polygon}],
fields: {...}, layout?} where polygon is [[x, y], ...] in image pixels.

Sources:
- CORD (naver-clova-ix/cord-v1, CC BY 4.0): parquet with image bytes +
  ground_truth JSON (valid_line words with quads, gt_parse fields).
- ICDAR 2015 GT text lines: "x1,y1,x2,y2,x3,y3,x4,y4,transcription" per line.
- PageGlyph JSONL manifests: already close; normalized into the same shape.

Images downloaded from CORD are written under fixtures/datasets/ (gitignored);
the manifest (texts/polygons/fields from a CC BY dataset) is committed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]


def cord_to_common(ground_truth: str, image_relpath: str) -> dict[str, Any]:
    data = json.loads(ground_truth)
    lines: list[dict[str, Any]] = []
    for entry in data.get("valid_line") or []:
        words = entry.get("words") or []
        if not words:
            continue
        text = " ".join(word.get("text", "") for word in words).strip()
        xs = [int(word["quad"][key]) for word in words for key in ("x1", "x2", "x3", "x4")]
        ys = [int(word["quad"][key]) for word in words for key in ("y1", "y2", "y3", "y4")]
        polygon = [[min(xs), min(ys)], [max(xs), min(ys)], [max(xs), max(ys)], [min(xs), max(ys)]]
        lines.append({"text": text, "polygon": polygon, "category": entry.get("category", "")})
    parsed = data.get("gt_parse") or {}
    total = ((parsed.get("total") or {}).get("total_price") or "").replace(",", "")
    fields: dict[str, Any] = {}
    try:
        if total:
            fields["total"] = float(total)
    except ValueError:
        pass
    menu = parsed.get("menu") or []
    if menu:
        fields["menu_items"] = len(menu)
    return {
        "image": image_relpath,
        "source": "naver-clova-ix/cord-v1",
        "license": "CC-BY-4.0",
        "split": "eval",
        "lang": "en",
        "lines": lines,
        "fields": fields,
    }


def icdar2015_to_common(
    gt_text: str, image_relpath: str, source: str = "ICDAR2015"
) -> dict[str, Any]:
    lines: list[dict[str, Any]] = []
    for raw in gt_text.splitlines():
        if not raw.strip():
            continue
        parts = raw.split(",", 8)
        if len(parts) < 9:
            continue
        try:
            coords = [int(float(p)) for p in parts[:8]]
        except ValueError:
            continue
        polygon = [
            [coords[0], coords[1]],
            [coords[2], coords[3]],
            [coords[4], coords[5]],
            [coords[6], coords[7]],
        ]
        lines.append({"text": parts[8].strip(), "polygon": polygon})
    return {
        "image": image_relpath,
        "source": source,
        "license": "see-dataset-terms",
        "split": "eval",
        "lang": "en",
        "lines": lines,
        "fields": {},
    }


def our_manifest_to_common(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        if not raw.strip():
            continue
        item = json.loads(raw)
        lines: list[dict[str, Any]] = []
        for box in item.get("groups") or item.get("boxes") or []:
            x, y, w, h = (int(v) for v in box)
            lines.append({"text": "", "polygon": [[x, y], [x + w, y], [x + w, y + h], [x, y + h]]})
        rows.append(
            {
                "image": item["image"],
                "source": path.name,
                "license": "project-fixture",
                "split": "tuning",
                "lang": item.get("lang", "ja"),
                "text": item.get("text", ""),
                "lines": lines,
                "fields": item.get("fields") or {},
            }
        )
    return rows


def dump_cord_subset(parquet_path: Path, out_dir: Path, limit: int) -> list[dict[str, Any]]:
    import pyarrow.parquet as pq

    table = pq.read_table(parquet_path, columns=["image", "ground_truth"])
    rows: list[dict[str, Any]] = []
    out_dir.mkdir(parents=True, exist_ok=True)
    for index in range(min(limit, table.num_rows)):
        image = table.column("image")[index].as_py()
        blob = (image or {}).get("bytes") or b""
        name = f"cord-{index:04d}.jpg"
        (out_dir / name).write_bytes(blob)
        digest = hashlib.sha256(blob).hexdigest()
        common = cord_to_common(
            table.column("ground_truth")[index].as_py(), f"fixtures/datasets/cord-val/{name}"
        )
        common["sha256"] = digest
        rows.append(common)
    return rows


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cord-parquet", default=None, help="path to cord-v1 validation parquet")
    parser.add_argument("--cord-limit", type=int, default=12)
    parser.add_argument("--out-dir", default=str(ROOT / "fixtures" / "datasets" / "cord-val"))
    args = parser.parse_args()
    rows: list[dict[str, Any]] = []
    if args.cord_parquet:
        rows += dump_cord_subset(Path(args.cord_parquet), Path(args.out_dir), args.cord_limit)
        manifest = Path(args.out_dir) / "manifest.jsonl"
        manifest.parent.mkdir(parents=True, exist_ok=True)
        manifest.write_text(
            "\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n",
            encoding="utf-8",
        )
    print(f"converted {len(rows)} rows -> {args.out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
