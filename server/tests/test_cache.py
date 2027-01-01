from __future__ import annotations

import sqlite3

import pytest

from pageglyph.core.cache import Cache, digest
from pageglyph.core.types import OcrResult, Rect, TextLine


def test_translation_roundtrip(tmp_path):
    cache = Cache(tmp_path / "c.sqlite3", enabled=True)
    assert cache.get_translations("mlx", "m", "ja", "en", ["こんにちは"]) == {}
    cache.put_translations("mlx", "m", "ja", "en", {"こんにちは": "hello"})
    assert cache.get_translations("mlx", "m", "ja", "en", ["こんにちは"]) == {"こんにちは": "hello"}
    assert cache.stats()["translations"]["entries"] == 1


def test_cache_key_includes_model_and_languages(tmp_path):
    cache = Cache(tmp_path / "c.sqlite3", enabled=True)
    cache.put_translations("mlx", "model-a", "ja", "en", {"x": "y"})
    assert cache.get_translations("mlx", "model-b", "ja", "en", ["x"]) == {}
    assert cache.get_translations("mlx", "model-a", "ja", "fr", ["x"]) == {}


def test_ocr_roundtrip(tmp_path):
    cache = Cache(tmp_path / "c.sqlite3", enabled=True)
    key = digest("ocr", b"image")
    lines = [TextLine(text="hello", rect=Rect(1, 2, 3, 4), score=0.9, direction="vertical")]
    cache.put_ocr(key, OcrResult(lines=lines, engine="fake"))
    loaded = cache.get_ocr(key)
    assert loaded is not None
    assert loaded.lines[0].text == "hello"
    assert loaded.lines[0].rect.y == 2
    assert loaded.lines[0].direction == "vertical"


def test_image_roundtrip(tmp_path):
    cache = Cache(tmp_path / "c.sqlite3", enabled=True)
    cache.put_image("key", b"\x00\x01", "image/jpeg")
    assert cache.get_image("key") == (b"\x00\x01", "image/jpeg", "")


def test_disabled_cache_is_noop(tmp_path):
    cache = Cache(tmp_path / "c.sqlite3", enabled=False)
    cache.put_translations("e", "m", "ja", "en", {"a": "b"})
    assert cache.get_translations("e", "m", "ja", "en", ["a"]) == {}
    assert cache.stats() == {"enabled": False}


def test_clear(tmp_path):
    cache = Cache(tmp_path / "c.sqlite3", enabled=True)
    cache.put_translations("e", "m", "ja", "en", {"a": "b"})
    cache.clear()
    assert cache.get_translations("e", "m", "ja", "en", ["a"]) == {}


def test_prune(tmp_path):
    cache = Cache(tmp_path / "c.sqlite3", enabled=True)
    cache.put_translations("e", "m", "ja", "en", {"a": "b"})
    assert cache.prune(days=0) == 0
    assert cache.prune(days=1) == 0


def test_page_stats_are_persisted_and_averaged(tmp_path):
    cache = Cache(tmp_path / "c.sqlite3", enabled=True)
    cache.record_page(kind="/translate", pages=2, seconds=10, engine="fake", model="m")
    cache.record_page(kind="/translate", pages=1, seconds=6, engine="fake", model="m")
    stats = cache.page_stats()
    assert stats["pages"] == 3
    assert stats["samples"] == 2
    assert stats["avgSeconds"] > 0
    assert stats["p50Seconds"] >= 0
    cache.close()
    reopened = Cache(tmp_path / "c.sqlite3", enabled=True)
    assert reopened.page_stats()["samples"] == 2
    reopened.clear()
    assert reopened.page_stats()["samples"] == 0


def test_translation_cache_capacity_evicts_oldest(tmp_path):
    cache = Cache(tmp_path / "c.sqlite3", enabled=True, max_entries=3)
    for index in range(5):
        cache.put_translations("e", "m", "ja", "en", {f"s{index}": f"t{index}"})
    count = cache.connection().execute("SELECT COUNT(*) FROM translations").fetchone()[0]
    assert count == 3
    found = cache.get_translations("e", "m", "ja", "en", ["s0", "s4"])
    assert "s4" in found
    assert "s0" not in found


def test_failed_batch_write_leaves_no_partial_rows(tmp_path):
    cache = Cache(tmp_path / "c.sqlite3", enabled=True)
    with pytest.raises(sqlite3.IntegrityError):
        cache.put_translations("e", "m", "ja", "en", {"ok": "fine", "bad": None})  # type: ignore[dict-item]
    assert cache.get_translations("e", "m", "ja", "en", ["ok"]) == {}
    cache.put_ocr(digest("ocr", b"image"), OcrResult(lines=[], engine="fake"))
    assert cache.connection().execute("SELECT COUNT(*) FROM translations").fetchone()[0] == 0


def test_committed_rows_survive_reopen(tmp_path):
    cache = Cache(tmp_path / "c.sqlite3", enabled=True)
    cache.put_translations("e", "m", "ja", "en", {"a": "b"})
    cache.close()
    reopened = Cache(tmp_path / "c.sqlite3", enabled=True)
    assert reopened.get_translations("e", "m", "ja", "en", ["a"]) == {"a": "b"}


def test_image_cache_capacity_evicts_oldest(tmp_path):
    cache = Cache(tmp_path / "c.sqlite3", enabled=True, max_image_entries=2)
    for index in range(4):
        cache.put_image(f"k{index}", b"payload", "image/png")
    count = cache.connection().execute("SELECT COUNT(*) FROM images").fetchone()[0]
    assert count == 2
    assert cache.get_image("k0") is None
    assert cache.get_image("k3") is not None


def test_ocr_cache_capacity_evicts_oldest(tmp_path):
    cache = Cache(tmp_path / "c.sqlite3", enabled=True, max_ocr_entries=2)
    lines = [TextLine(text="a", rect=Rect(0, 0, 1, 1), score=0.9, direction="horizontal")]
    for index in range(4):
        key = digest("ocr", f"img{index}")
        cache.put_ocr(key, OcrResult(lines=lines, engine="fake"))
    count = cache.connection().execute("SELECT COUNT(*) FROM ocr").fetchone()[0]
    assert count == 2
    assert cache.get_ocr(digest("ocr", "img0")) is None
    assert cache.get_ocr(digest("ocr", "img3")) is not None


def test_page_stats_capacity_evicts_oldest(tmp_path):
    cache = Cache(tmp_path / "c.sqlite3", enabled=True, max_page_stats_entries=3)
    for _ in range(5):
        cache.record_page(kind="/translate", pages=1, seconds=1.0, engine="e", model="m")
    count = cache.connection().execute("SELECT COUNT(*) FROM page_stats").fetchone()[0]
    assert count == 3


def test_stats_includes_cap_information(tmp_path):
    cache = Cache(
        tmp_path / "c.sqlite3",
        enabled=True,
        max_entries=100,
        max_ocr_entries=50,
        max_image_entries=20,
        max_page_stats_entries=200,
    )
    s = cache.stats()
    assert s["translations"]["cap"] == 100
    assert s["ocr"]["cap"] == 50
    assert s["images"]["cap"] == 20
    assert s["page_stats"]["cap"] == 200
