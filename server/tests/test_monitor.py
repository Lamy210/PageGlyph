from __future__ import annotations

import time

from pageglyph.core.monitor import Monitor


def test_monitor_tracks_stages_and_history():
    monitor = Monitor()
    request_id = monitor.begin("/translate")
    monitor.progress(request_id, "ocr", done=0, total=1)
    snapshot = monitor.snapshot()
    assert len(snapshot["active"]) == 1
    assert snapshot["active"][0]["stage"] == "ocr"
    monitor.finish(request_id, success=True, summary={"cached": True, "boxes": 3})
    snapshot = monitor.snapshot()
    assert snapshot["active"] == []
    assert snapshot["recent"][0]["success"] is True
    assert snapshot["counters"]["cacheHits"] == 1


def test_monitor_failure_counter():
    monitor = Monitor()
    request_id = monitor.begin("/api/v1/translate/pdf")
    time.sleep(0.001)
    monitor.finish(request_id, success=False, stage="error")
    snapshot = monitor.snapshot()
    assert snapshot["counters"]["failed"] == 1
    assert snapshot["recent"][0]["elapsedMs"] >= 0


def test_status_endpoint_reports_runtime(client):
    for path in ("/api/v1/translate/text",):
        response = client.post(path, json={"texts": ["こんにちは世界"], "targetLang": "en"})
        assert response.status_code == 200
    body = client.get("/api/v1/status").json()
    assert body["status"] == "ok"
    assert body["ocr"] == "fake-ocr"
    assert body["translation"] == "fake"
    assert body["counters"]["requests"] >= 1
    assert body["recent"]


def test_monitor_active_metadata_and_page_stats():
    monitor = Monitor()
    request_id = monitor.begin("/api/v1/translate/image")
    monitor.update(request_id, width=690, height=8785, preview=["hello"], pages=1)
    snap = monitor.snapshot()
    assert snap["active"][0]["meta"]["width"] == 690
    assert snap["active"][0]["meta"]["preview"] == ["hello"]
    monitor.finish(request_id, success=True, summary={"pages": 2, "cached": False})
    snap = monitor.snapshot()
    assert snap["pageStats"]["pages"] == 2
    assert snap["pageStats"]["samples"] == 1
    assert snap["pageStats"]["avgSeconds"] >= 0


def test_cached_pages_are_not_counted_in_page_stats():
    monitor = Monitor()
    request_id = monitor.begin("/api/v1/translate/image")
    monitor.finish(request_id, success=True, summary={"pages": 1, "cached": True})
    assert monitor.snapshot()["pageStats"]["samples"] == 0


def test_snapshot_does_not_expose_mutable_meta():
    monitor = Monitor()
    request_id = monitor.begin("/api/v1/translate/image")
    monitor.update(request_id, preview=["old"])
    snapshot = monitor.snapshot()
    monitor.update(request_id, preview=["new"])
    assert snapshot["active"][0]["meta"]["preview"] == ["old"]


def test_previews_can_be_disabled():
    monitor = Monitor(store_previews=False)
    request_id = monitor.begin("/api/v1/translate/image")
    monitor.update(request_id, preview=["secret"], width=100)
    active = monitor.snapshot()["active"][0]["meta"]
    assert "preview" not in active
    assert active["width"] == 100
    monitor.finish(request_id, success=True, summary={"pages": 1, "preview": ["secret"]})
    assert "preview" not in monitor.snapshot()["recent"][0]["summary"]
