from __future__ import annotations

import importlib.util
from pathlib import Path

from pageglyph.core.types import Rect, TextLine

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "eval_ocr.py"


def load_module():
    spec = importlib.util.spec_from_file_location("eval_ocr", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_region_metrics_perfect_and_reversed():
    module = load_module()
    boxes = [[0, 0, 100, 40], [0, 100, 100, 40], [200, 0, 100, 40]]
    lines = [
        TextLine(text="a", rect=Rect(10, 10, 50, 10)),
        TextLine(text="b", rect=Rect(10, 110, 50, 10)),
        TextLine(text="c", rect=Rect(210, 10, 50, 10)),
    ]

    perfect = module.region_metrics(lines, boxes, [0, 1, 2])
    assert perfect["detection_recall"] == 1.0
    assert perfect["detection_precision"] == 1.0
    assert perfect["reading_order_accuracy"] == 1.0

    reversed_lines = list(reversed(lines))
    reversed_result = module.region_metrics(reversed_lines, boxes, [0, 1, 2])
    assert reversed_result["reading_order_accuracy"] == 0.0


def test_region_metrics_missed_box():
    module = load_module()
    boxes = [[0, 0, 100, 40], [0, 100, 100, 40]]
    lines = [TextLine(text="a", rect=Rect(10, 10, 50, 10))]

    result = module.region_metrics(lines, boxes, [0, 1])

    assert result["detection_recall"] == 0.5
    assert result["detection_precision"] == 1.0


def test_grouping_f1_perfect_and_partial():
    module = load_module()
    gt = [(0, 0, 100, 40), (0, 100, 100, 40)]

    perfect = module.grouping_f1([(0, 0, 100, 40), (0, 100, 100, 40)], gt)
    assert perfect["grouping_f1"] == 1.0

    partial = module.grouping_f1([(0, 0, 100, 40)], gt)
    assert partial["grouping_recall"] == 0.5
    assert partial["grouping_precision"] == 1.0

    none = module.grouping_f1([(500, 500, 100, 40)], gt)
    assert none["grouping_f1"] == 0.0
