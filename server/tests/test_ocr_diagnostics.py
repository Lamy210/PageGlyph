from __future__ import annotations

from types import SimpleNamespace

from PIL import Image

from pageglyph.ocr.rapidocr import RapidOcrEngine


class FakeRapid:
    def __call__(self, array):
        return SimpleNamespace(
            boxes=[
                [(0, 0), (100, 0), (100, 30), (0, 30)],
                [(0, 40), (100, 40), (100, 70), (0, 70)],
                [(0, 80), (100, 80), (100, 110), (0, 110)],
            ],
            txts=["kept text", "low score text", ""],
            scores=[0.99, 0.05, 0.9],
        )


def test_rapidocr_diagnostics_counts_drops():
    engine = RapidOcrEngine(min_score=0.3)
    engine._engine = FakeRapid()

    result = engine._recognize(Image.new("RGB", (200, 150), "white"), ["en"])

    assert [line.text for line in result.lines] == ["kept text"]
    diagnostics = engine.last_diagnostics
    assert diagnostics["raw_boxes"] == 3
    assert diagnostics["kept"] == 1
    assert diagnostics["dropped_low_score"] == 1
    assert diagnostics["dropped_empty"] == 1
    assert diagnostics["max_score"] == 0.99
