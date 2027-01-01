from __future__ import annotations

import asyncio
import threading
import time

import pytest

from pageglyph.api.deps import run_cancellable
from pageglyph.config import JobsSettings
from pageglyph.core.jobs import JobCancelled, JobRejected, JobScheduler


class FakeRequest:
    def __init__(self, disconnect_after: int | None = None) -> None:
        self.calls = 0
        self.disconnect_after = disconnect_after

    async def is_disconnected(self) -> bool:
        self.calls += 1
        return self.disconnect_after is not None and self.calls >= self.disconnect_after


def make_scheduler(**overrides) -> JobScheduler:
    defaults = {
        "ocr_concurrency": 1,
        "translate_concurrency": 1,
        "render_concurrency": 1,
        "max_waiters": 2,
        "queue_timeout_s": 5.0,
    }
    defaults.update(overrides)
    return JobScheduler(JobsSettings(**defaults))


def wait_for(predicate, timeout: float = 2.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.01)
    raise AssertionError("condition was not reached")


def test_stage_limits_concurrency():
    scheduler = make_scheduler(queue_timeout_s=0.1)
    holding = threading.Event()
    release = threading.Event()

    def hold() -> None:
        with scheduler.stage("ocr"):
            holding.set()
            release.wait(5)

    worker = threading.Thread(target=hold)
    worker.start()
    assert holding.wait(2)
    try:
        with pytest.raises(JobRejected) as excinfo, scheduler.stage("ocr", cancel_event=None):
            pass
        assert excinfo.value.status == 503
    finally:
        release.set()
        worker.join(5)


def test_rejects_when_waiter_queue_is_full():
    scheduler = make_scheduler(max_waiters=1, queue_timeout_s=5.0)
    holding = threading.Event()
    release = threading.Event()
    waiter_started = threading.Event()

    def hold() -> None:
        with scheduler.stage("ocr"):
            holding.set()
            release.wait(5)

    def wait() -> None:
        waiter_started.set()
        with scheduler.stage("ocr"):
            pass

    holder = threading.Thread(target=hold)
    holder.start()
    assert holding.wait(2)
    waiter = threading.Thread(target=wait)
    waiter.start()
    assert waiter_started.wait(2)
    wait_for(lambda: scheduler.snapshot()["stages"]["ocr"]["waiting"] == 1)

    try:
        with pytest.raises(JobRejected) as excinfo, scheduler.stage("ocr"):
            pass
        assert excinfo.value.status == 429
        assert excinfo.value.retry_after >= 1
    finally:
        release.set()
        holder.join(5)
        waiter.join(5)


def test_cancel_while_waiting():
    scheduler = make_scheduler()
    cancel = threading.Event()
    cancel.set()

    with pytest.raises(JobCancelled), scheduler.stage("ocr", cancel_event=cancel):
        pass

    stats = scheduler.snapshot()["stages"]["ocr"]
    assert stats["cancelled"] == 1
    assert stats["waiting"] == 0


def test_disabled_scheduler_is_a_noop():
    scheduler = make_scheduler(enabled=False)

    with scheduler.stage("ocr"):
        pass

    stats = scheduler.snapshot()["stages"]["ocr"]
    assert stats["completed"] == 0
    assert stats["waiting"] == 0


def test_snapshot_and_prometheus_include_stage_state():
    scheduler = make_scheduler()
    with scheduler.stage("translate"):
        pass

    snapshot = scheduler.snapshot()
    assert snapshot["enabled"] is True
    assert snapshot["stages"]["translate"]["completed"] == 1

    text = scheduler.prometheus()
    assert 'pageglyph_jobs_active{stage="translate"} 0' in text
    assert 'pageglyph_jobs_completed{stage="translate"} 1' in text


def test_job_rejection_maps_to_429(client, pipeline, monkeypatch):
    def reject(*args, **kwargs):
        raise JobRejected("translate", status=429, retry_after=2.0, reason="queue full")

    monkeypatch.setattr(pipeline, "translate_texts", reject)

    response = client.post("/api/v1/translate/text", json={"texts": ["hello"]})

    assert response.status_code == 429
    assert response.headers["retry-after"] == "2"
    body = response.json()
    assert body["error"]["type"] == "busy"
    assert body["error"]["stage"] == "translate"


def test_job_cancellation_maps_to_499(client, pipeline, monkeypatch):
    def cancel(*args, **kwargs):
        raise JobCancelled("translate")

    monkeypatch.setattr(pipeline, "translate_texts", cancel)

    response = client.post("/api/v1/translate/text", json={"texts": ["hello"]})

    assert response.status_code == 499
    assert response.json()["error"]["type"] == "cancelled"


def test_status_exposes_jobs(client):
    body = client.get("/api/v1/status").json()

    assert body["jobs"]["enabled"] is True
    assert body["jobs"]["stages"]["ocr"]["limit"] >= 1
    assert body["jobs"]["stages"]["translate"]["waiting"] == 0


def test_metrics_exposes_job_gauges(client):
    text = client.get("/metrics").text

    assert 'pageglyph_jobs_active{stage="ocr"}' in text
    assert 'pageglyph_jobs_rejected{stage="translate"}' in text


def test_run_cancellable_stops_on_disconnect():
    stopped = threading.Event()

    def work(*, cancel_event):
        while not cancel_event.is_set():
            time.sleep(0.01)
        stopped.set()
        raise JobCancelled("request")

    request = FakeRequest(disconnect_after=2)
    with pytest.raises(JobCancelled):
        asyncio.run(run_cancellable(request, work, timeout=5))

    assert stopped.wait(2)


def test_run_cancellable_times_out_and_signals_worker():
    stopped = threading.Event()

    def work(*, cancel_event):
        cancel_event.wait(2)
        stopped.set()
        return "late"

    with pytest.raises(TimeoutError):
        asyncio.run(run_cancellable(FakeRequest(), work, timeout=0.05))

    assert stopped.wait(2)


def test_stage_logs_job_id_and_state(caplog):
    """Structured log records contain job_id, stage, state and no document content."""
    import logging

    scheduler = make_scheduler()
    caplog.set_level(logging.INFO, logger="pageglyph.core.jobs")

    with scheduler.stage("ocr", job_id="abc12345"):
        pass

    records = [
        r for r in caplog.records if getattr(r, "job_id", None) == "abc12345"
    ]
    states = [getattr(r, "state", None) for r in records]
    stages = [getattr(r, "stage", None) for r in records]

    assert "queued" in states
    assert "started" in states
    assert "completed" in states
    assert all(s == "ocr" for s in stages)
    # Ensure no document content leaks into any log record
    for r in caplog.records:
        msg = r.getMessage() if hasattr(r, "getMessage") else str(r.msg)
        assert "abc12345" not in msg or "job stage" in msg


def test_stage_logs_rejection_with_job_id(caplog):
    """Rejection log records include the job_id."""
    import logging

    scheduler = make_scheduler(queue_timeout_s=0.1)
    holding = threading.Event()
    release = threading.Event()

    def hold() -> None:
        with scheduler.stage("ocr"):
            holding.set()
            release.wait(5)

    worker = threading.Thread(target=hold)
    worker.start()
    caplog.set_level(logging.INFO, logger="pageglyph.core.jobs")
    try:
        with pytest.raises(JobRejected):
            with scheduler.stage("ocr", job_id="rej99"):
                pass
        rejected = [
            r
            for r in caplog.records
            if getattr(r, "state", None) == "rejected"
            and getattr(r, "job_id", None) == "rej99"
        ]
        assert len(rejected) >= 1
        assert rejected[0].stage == "ocr"
    finally:
        release.set()
        worker.join(5)
