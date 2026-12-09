from __future__ import annotations

import io
import json
import time
from dataclasses import asdict

from PIL import Image

from pageglyph.pdf.jobs import PdfJob, PdfJobStore
from pageglyph.translate.base import TranslationCancelled


def sample_pdf() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (240, 160), "white").save(buffer, format="PDF")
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
