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
