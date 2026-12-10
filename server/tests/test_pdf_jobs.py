from __future__ import annotations

import io
import json
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict

from PIL import Image

from pageglyph.core.jobs import JobCancelled, JobRejected
from pageglyph.pdf import jobs as jobs_module
from pageglyph.pdf.jobs import PdfJob, PdfJobStore
from pageglyph.translate.base import TranslationCancelled


def sample_pdf() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (240, 160), "white").save(buffer, format="PDF")
    return buffer.getvalue()


def two_page_pdf() -> bytes:
    pages = [Image.new("RGB", (240, 160), color) for color in ("white", "black")]
    buffer = io.BytesIO()
    pages[0].save(buffer, format="PDF", save_all=True, append_images=pages[1:], resolution=72)
    return buffer.getvalue()


def wait_for_job(client, job_id: str, timeout: float = 15.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        body = client.get(f"/api/v1/translate/pdf/jobs/{job_id}").json()
        if body["status"] in {"completed", "failed", "cancelled", "partial"}:
            return body
        time.sleep(0.05)
    raise AssertionError(f"job did not finish: {body}")


def test_pdf_job_completes_and_returns_result(client):
    response = client.post(
        "/api/v1/translate/pdf/jobs",
        files={"file": ("sample.pdf", sample_pdf(), "application/pdf")},
        data={"sourceLang": "en", "targetLang": "ja"},
    )
    assert response.status_code == 202
    job = response.json()
    assert job["status"] in {"queued", "running"}

    final = wait_for_job(client, job["id"])
    assert final["status"] == "completed"
    assert final["pages"] == 1
    assert final["resultUrl"]

    result = client.get(final["resultUrl"])
    assert result.status_code == 200
    assert result.content.startswith(b"%PDF")


def test_pdf_job_can_be_cancelled(client, pipeline, monkeypatch):
    def slow_translate(*args, cancel_event=None, **kwargs):
        while not (cancel_event and cancel_event.is_set()):
            time.sleep(0.01)
        raise TranslationCancelled("cancelled")

    monkeypatch.setattr(pipeline, "translate_image", slow_translate)

    response = client.post(
        "/api/v1/translate/pdf/jobs",
        files={"file": ("sample.pdf", sample_pdf(), "application/pdf")},
        data={"sourceLang": "en", "targetLang": "ja"},
    )
    assert response.status_code == 202
    job_id = response.json()["id"]

    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        status = client.get(f"/api/v1/translate/pdf/jobs/{job_id}").json()["status"]
        if status == "running":
            break
        time.sleep(0.02)

    cancel = client.delete(f"/api/v1/translate/pdf/jobs/{job_id}")
    assert cancel.status_code == 200

    final = wait_for_job(client, job_id)
    assert final["status"] == "cancelled"
    assert client.get(f"/api/v1/translate/pdf/jobs/{job_id}/result").status_code == 409


def test_restart_marks_unfinished_job_failed(settings):
    directory = settings.home / "jobs" / "pdf" / "restartjob"
    directory.mkdir(parents=True)
    now = time.time()
    job = PdfJob(
        id="restartjob",
        status="running",
        created=now,
        updated=now,
        source_lang="ja",
        target_lang="en",
    )
    (directory / "meta.json").write_text(json.dumps(asdict(job)), encoding="utf-8")

    store = PdfJobStore(settings)

    loaded = store.get("restartjob")
    assert loaded is not None
    assert loaded.status == "failed"
    assert "restarted" in loaded.error


def test_pdf_job_admission_limit(client, pipeline, settings, monkeypatch):
    settings.pdf.job_max_active = 1
    settings.pdf.job_max_queued = 0
    store = client.app.state.pdf_jobs
    store.max_active = 1
    store.max_queued = 0

    def slow_translate(*args, cancel_event=None, **kwargs):
        while not (cancel_event and cancel_event.is_set()):
            time.sleep(0.01)
        raise TranslationCancelled("cancelled")

    monkeypatch.setattr(pipeline, "translate_image", slow_translate)
    first = client.post(
        "/api/v1/translate/pdf/jobs",
        files={"file": ("sample.pdf", sample_pdf(), "application/pdf")},
    )
    assert first.status_code == 202
    try:
        second = client.post(
            "/api/v1/translate/pdf/jobs",
            files={"file": ("sample.pdf", sample_pdf(), "application/pdf")},
        )
        assert second.status_code == 429
    finally:
        client.delete(f"/api/v1/translate/pdf/jobs/{first.json()['id']}")
        wait_for_job(client, first.json()["id"])


def test_terminal_pdf_job_can_be_deleted(client):
    response = client.post(
        "/api/v1/translate/pdf/jobs",
        files={"file": ("sample.pdf", sample_pdf(), "application/pdf")},
    )
    job_id = response.json()["id"]
    wait_for_job(client, job_id)

    deleted = client.delete(f"/api/v1/translate/pdf/jobs/{job_id}")

    assert deleted.status_code == 200
    assert deleted.json()["deleted"] is True
    assert client.get(f"/api/v1/translate/pdf/jobs/{job_id}").status_code == 404


def test_pdf_job_rejects_non_pdf(client):
    response = client.post(
        "/api/v1/translate/pdf/jobs",
        files={"file": ("note.txt", b"not a pdf", "text/plain")},
    )

    assert response.status_code == 400


def test_pdf_jobs_reject_cross_origin_pages(client):
    assert (
        client.get(
            "/api/v1/translate/pdf/jobs", headers={"origin": "https://evil.example"}
        ).status_code
        == 403
    )
    assert (
        client.get(
            "/api/v1/translate/pdf/jobs",
            headers={"origin": "chrome-extension://abcdefghijklmnop"},
        ).status_code
        == 200
    )


def test_scheduler_cancel_marks_job_cancelled(client, pipeline, monkeypatch):
    def cancel(*args, cancel_event=None, **kwargs):
        raise JobCancelled("translate")

    monkeypatch.setattr(pipeline, "translate_image", cancel)
    response = client.post(
        "/api/v1/translate/pdf/jobs",
        files={"file": ("sample.pdf", sample_pdf(), "application/pdf")},
    )
    job_id = response.json()["id"]

    final = wait_for_job(client, job_id)

    assert final["status"] == "cancelled"
    assert final["error"] == ""


def test_cancel_racing_with_completion_discards_result(client, pipeline, monkeypatch):
    store = client.app.state.pdf_jobs

    def complete_after_cancel(data, pipeline_arg, settings, **kwargs):
        job = store.list()[0]
        store.cancel(job.id)
        return b"%PDF-fake", []

    monkeypatch.setattr(jobs_module, "translate_pdf", complete_after_cancel)
    job = store.create(
        sample_pdf(),
        pipeline,
        client.app.state.settings,
        source_lang="en",
        target_lang="ja",
        dpi=72,
    )

    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        current = store.get(job.id)
        if current and current.status == "cancelled":
            break
        time.sleep(0.02)

    current = store.get(job.id)
    assert current is not None and current.status == "cancelled"
    assert store.result_path(job.id) is None


def test_concurrent_admission_burst_does_not_exceed_limit(client, pipeline, monkeypatch):
    store = client.app.state.pdf_jobs
    store.max_active = 1
    store.max_queued = 1

    def slow(*args, cancel_event=None, **kwargs):
        while not (cancel_event and cancel_event.is_set()):
            time.sleep(0.01)
        raise TranslationCancelled("cancelled")

    monkeypatch.setattr(pipeline, "translate_image", slow)
    accepted = 0
    rejected = 0

    def submit(_index):
        try:
            store.create(
                sample_pdf(),
                pipeline,
                client.app.state.settings,
                source_lang="en",
                target_lang="ja",
                dpi=72,
            )
            return "accepted"
        except JobRejected:
            return "rejected"

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(submit, range(12)))

    accepted = results.count("accepted")
    rejected = results.count("rejected")
    assert accepted == 2
    assert rejected == 10
    for job in store.list():
        if job.status not in {"completed", "failed", "cancelled"}:
            store.cancel(job.id)


def test_restart_fails_completed_job_without_result(settings):
    directory = settings.home / "jobs" / "pdf" / "missingresult"
    directory.mkdir(parents=True)
    now = time.time()
    job = PdfJob(
        id="missingresult",
        status="completed",
        created=now,
        updated=now,
        has_result=True,
    )
    (directory / "meta.json").write_text(json.dumps(asdict(job)), encoding="utf-8")

    store = PdfJobStore(settings)

    loaded = store.get("missingresult")
    assert loaded is not None
    assert loaded.status == "failed"
    assert "missing" in loaded.error


def test_pdf_job_resume_skips_checkpointed_pages(client, pipeline, monkeypatch):
    original = pipeline.translate_image
    calls = {"count": 0}

    def flaky(*args, **kwargs):
        calls["count"] += 1
        if calls["count"] == 2:
            raise RuntimeError("page two failed")
        return original(*args, **kwargs)

    monkeypatch.setattr(pipeline, "translate_image", flaky)
    created = client.post(
        "/api/v1/translate/pdf/jobs",
        files={"file": ("two.pdf", two_page_pdf(), "application/pdf")},
        data={"sourceLang": "en", "targetLang": "ja", "dpi": 72},
    )
    assert created.status_code == 202
    job_id = created.json()["id"]
    failed = wait_for_job(client, job_id)
    assert failed["status"] == "failed"
    assert calls["count"] == 2

    resumed = client.post(f"/api/v1/translate/pdf/jobs/{job_id}/resume")
    assert resumed.status_code == 202

    final = wait_for_job(client, job_id)
    assert final["status"] == "completed"
    assert final["pages"] == 2
    # Page 1 came from the checkpoint; only page 2 was translated again.
    assert calls["count"] == 3

    result = client.get(final["resultUrl"])
    assert result.status_code == 200
    assert result.content.startswith(b"%PDF")


def test_pdf_job_resume_rejects_running_job(client):
    created = client.post(
        "/api/v1/translate/pdf/jobs",
        files={"file": ("sample.pdf", sample_pdf(), "application/pdf")},
    )
    job_id = created.json()["id"]
    wait_for_job(client, job_id)

    response = client.post(f"/api/v1/translate/pdf/jobs/{job_id}/resume")

    assert response.status_code == 409
