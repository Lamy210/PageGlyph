from __future__ import annotations

import importlib.util
import json
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "dataset_adapter.py"


def load_module():
    spec = importlib.util.spec_from_file_location("dataset_adapter", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_cord_conversion_polygons_and_total():
    module = load_module()
    ground_truth = json.dumps(
        {
            "valid_line": [
                {
                    "words": [
                        {
                            "quad": {
                                "x1": 10,
                                "y1": 20,
                                "x2": 50,
                                "y2": 20,
                                "x3": 50,
                                "y3": 40,
                                "x4": 10,
                                "y4": 40,
                            },
                            "text": "TOTAL",
                        },
                        {
                            "quad": {
                                "x1": 60,
                                "y1": 20,
                                "x2": 110,
                                "y2": 20,
                                "x3": 110,
                                "y3": 40,
                                "x4": 60,
                                "y4": 40,
                            },
                            "text": "54.50",
                        },
                    ],
                    "category": "total.total_price",
                }
            ],
            "gt_parse": {"total": {"total_price": "54.50"}},
        }
    )

    row = module.cord_to_common(ground_truth, "fixtures/datasets/cord-val/x.jpg")

    assert row["lines"][0]["text"] == "TOTAL 54.50"
    assert row["lines"][0]["polygon"] == [[10, 20], [110, 20], [110, 40], [10, 40]]
    assert row["fields"]["total"] == 54.5
    assert row["license"] == "CC-BY-4.0"


def test_icdar2015_conversion():
    module = load_module()
    gt = "10,20,110,20,110,40,10,40,Hello World\n"

    row = module.icdar2015_to_common(gt, "img.jpg")

    assert row["lines"][0]["text"] == "Hello World"
    assert row["lines"][0]["polygon"] == [[10, 20], [110, 20], [110, 40], [10, 40]]


def test_jawildtext_conversion():
    module = load_module()
    row = {
        "subset": "receipt_kie",
        "polygons": [
            {"polygon": [[1, 2], [100, 2], [100, 20], [1, 20]], "text": "合計 1,234"},
        ],
        "fields": {
            "total_amount": {"value": "1,234"},
            "store_name": {"value": "テスト店"},
        },
    }

    common = module.jawildtext_to_common(row, "fixtures/datasets/jawildtext/x.jpg")

    assert common["source"] == "llm-jp/jawildtext"
    assert common["license"] == "Apache-2.0"
    assert common["lines"][0]["polygon"] == [[1, 2], [100, 2], [100, 20], [1, 20]]
    assert common["fields"]["total"] == 1234.0
    assert common["fields"]["company"] == "テスト店"
