"""Durable background jobs for scanned PDF translation.

Jobs are request-created but run outside the HTTP request. Metadata and results
live under the PageGlyph home directory so a finished job survives a restart.
A job that was running when the server stopped is marked failed explicitly; it
is never reported as complete.
"""

from __future__ import annotations

import json
import logging
import shutil
import threading
import time
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from pageglyph.config import Settings
from pageglyph.core.jobs import JobCancelled, JobRejected
from pageglyph.pdf.translate import translate_pdf
from pageglyph.translate.base import TranslationCancelled

log = logging.getLogger(__name__)

TERMINAL = {"completed", "failed", "cancelled", "partial"}


@dataclass
class PdfJob:
    id: str
    status: str
    created: float
    updated: float
    source_name: str = ""
    source_lang: str = "auto"
    target_lang: str = ""
    dpi: int | None = None
    pages: int = 0
    done: int = 0
    boxes: int = 0
    error: str = ""
    has_result: bool = False
    attempts: int = 0

    def to_dict(self, *, result_url: str = "") -> dict[str, Any]:
        return {
            "id": self.id,
            "status": self.status,
            "progress": {"done": self.done, "total": self.pages},
            "pages": self.pages,
            "boxes": self.boxes,
            "error": self.error,
            "created": self.created,
            "updated": self.updated,
            "resultUrl": result_url or None,
            "attempts": self.attempts,
        }


class PdfJobStore:
    def __init__(self, settings: Settings, *, max_jobs: int | None = None) -> None:
        self.root = settings.home / "jobs" / "pdf"
        self.root.mkdir(parents=True, exist_ok=True)
        self.max_jobs = max(1, max_jobs or settings.pdf.job_max_jobs)
        self.max_active = max(1, settings.pdf.job_max_active)
        self.max_queued = max(0, settings.pdf.job_max_queued)
        self.queue_timeout = max(1.0, settings.pdf.job_queue_timeout_s)
        self.ttl_days = max(0.0, settings.pdf.job_ttl_days)
        self._running = threading.BoundedSemaphore(self.max_active)
        self._lock = threading.Lock()
        self._records: dict[str, PdfJob] = {}
        self._events: dict[str, threading.Event] = {}
        self._threads: dict[str, threading.Thread] = {}
        self._load()
        self._prune()

    # -- public API ----------------------------------------------------
    def create(
        self,
        data: bytes,
        pipeline: Any,
        settings: Settings,
        *,
        source_lang: str,
        target_lang: str,
        dpi: int | None,
        source_name: str = "",
    ) -> PdfJob:
        job_id = uuid.uuid4().hex[:16]
        now = time.time()
        job = PdfJob(
            id=job_id,
            status="queued",
            created=now,
            updated=now,
            source_name=source_name,
            source_lang=source_lang,
            target_lang=target_lang,
            dpi=dpi,
        )
        event = threading.Event()
        with self._lock:
            pending = sum(1 for item in self._records.values() if item.status not in TERMINAL)
            if pending >= self.max_active + self.max_queued:
                raise JobRejected(
                    "pdf",
                    status=429,
                    retry_after=2.0,
                    reason="too many PDF jobs queued",
                )
            # Reserve the slot and register the cancellation event in the same
            # critical section, so a burst cannot pass the admission check and a
            # cancel cannot miss an event that is created later.
            self._records[job_id] = job
            self._events[job_id] = event
        directory = self.root / job_id
        try:
            directory.mkdir(parents=True, exist_ok=True)
            (directory / "source.pdf").write_bytes(data)
            with self._lock:
                self._save(job)
        except OSError as exc:
            with self._lock:
                self._records.pop(job_id, None)
                self._events.pop(job_id, None)
            shutil.rmtree(directory, ignore_errors=True)
            raise RuntimeError(f"could not store PDF job: {exc}") from exc
        thread = threading.Thread(
            target=self._run,
            args=(job_id, data, pipeline, settings, event),
            name=f"pageglyph-pdf-{job_id}",
            daemon=True,
        )
        with self._lock:
            self._threads[job_id] = thread
        thread.start()
        return job

    def get(self, job_id: str) -> PdfJob | None:
        with self._lock:
            return self._records.get(job_id)

    def list(self) -> list[PdfJob]:
        with self._lock:
            return sorted(self._records.values(), key=lambda job: job.created, reverse=True)

    def result_path(self, job_id: str) -> Path | None:
        job = self.get(job_id)
        if job is None or job.status != "completed" or not job.has_result:
            return None
        path = self.root / job_id / "result.pdf"
        return path if path.is_file() else None

    def cancel(self, job_id: str) -> PdfJob | None:
        with self._lock:
            job = self._records.get(job_id)
            if job is None:
                return None
            if job.status in TERMINAL:
                return job
            job.status = "cancelling"
            job.updated = time.time()
            self._save(job)
            event = self._events.get(job_id)
            if event is not None:
                event.set()
        return job

    def shutdown(self) -> None:
        for event in list(self._events.values()):
            event.set()
        for thread in list(self._threads.values()):
            thread.join(timeout=2.0)

    # -- worker --------------------------------------------------------
    def _run(
        self,
        job_id: str,
        data: bytes,
        pipeline: Any,
        settings: Settings,
        event: threading.Event,
    ) -> None:
        if self.get(job_id) is None:
            return
        deadline = time.monotonic() + self.queue_timeout
        while True:
            if event.is_set():
                self._finish(job_id, "cancelled")
                return
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                self._finish(job_id, "failed", error="PDF job queue wait timed out")
                return
            if self._running.acquire(timeout=min(0.1, remaining)):
                break
        try:
            self._execute(job_id, data, pipeline, settings, event)
        finally:
            self._running.release()

    def _execute(
        self,
        job_id: str,
        data: bytes,
        pipeline: Any,
        settings: Settings,
        event: threading.Event,
    ) -> None:
        job = self.get(job_id)
        if job is None:
            return
        with self._lock:
            job.attempts += 1
            if (
                event.is_set()
                or job.status in {"cancelling", "cancelled"}
                or job.status in TERMINAL
            ):
                if job.status not in TERMINAL:
                    job.status = "cancelled"
                    job.updated = time.time()
                    self._save(job)
                return
            job.status = "running"
            job.updated = time.time()
            self._save(job)

        def progress(done: int, total: int) -> None:
            with self._lock:
                job.done = done
                job.pages = total
                job.updated = time.time()
                try:
                    self._save(job)
                except OSError as exc:
                    log.warning("could not persist PDF job progress: %s", exc)

        try:
            output, pages = translate_pdf(
                data,
                pipeline,
                settings,
                source_lang=job.source_lang,
                target_lang=job.target_lang,
                dpi=job.dpi,
                progress=progress,
                cancel_event=event,
            )
        except (TranslationCancelled, JobCancelled):
            self._finish(job_id, "cancelled")
            return
        except Exception as exc:
            self._finish(job_id, "failed", error=str(exc))
            return

        directory = self.root / job_id
        result = directory / "result.pdf"
        try:
            result.write_bytes(output)
        except OSError as exc:
            self._finish(job_id, "failed", error=f"could not write result: {exc}")
            return
        with self._lock:
            current = self._records.get(job_id)
            if current is None:
                return
            if event.is_set() or current.status in {"cancelling", "cancelled"}:
                current.status = "cancelled"
                current.has_result = False
                current.updated = time.time()
                self._save(current)
                discard = True
            else:
                current.pages = len(pages)
                current.done = len(pages)
                current.boxes = sum(page.boxes for page in pages)
                current.status = "completed"
                current.has_result = True
                current.updated = time.time()
                self._save(current)
                discard = False
        if discard:
            result.unlink(missing_ok=True)
            return
        self._prune()

    def remove(self, job_id: str) -> PdfJob | None:
        """Delete a terminal job; active jobs must be cancelled first."""
        with self._lock:
            job = self._records.get(job_id)
            if job is None or job.status not in TERMINAL:
                return job
            self._records.pop(job_id, None)
            self._events.pop(job_id, None)
            self._threads.pop(job_id, None)
        shutil.rmtree(self.root / job_id, ignore_errors=True)
        return job

    def _finish(self, job_id: str, status: str, *, error: str = "") -> None:
        with self._lock:
            job = self._records.get(job_id)
            if job is None or job.status in TERMINAL:
                return
            final_status = "cancelled" if job.status == "cancelling" else status
            job.status = final_status
            job.error = "" if final_status == "cancelled" else error
            job.has_result = False
            job.updated = time.time()
            try:
                self._save(job)
            except OSError as exc:
                log.warning("could not persist PDF job finish: %s", exc)
        result = self.root / job_id / "result.pdf"
        if result.exists():
            result.unlink(missing_ok=True)
        self._prune()

    # -- persistence ---------------------------------------------------
    def _load(self) -> None:
        if not self.root.is_dir():
            return
        orphan_cutoff = time.time() - max(self.ttl_days * 86400, 86400)
        for directory in self.root.iterdir():
            if not directory.is_dir():
                continue
            meta = directory / "meta.json"
            if not meta.is_file():
                try:
                    if directory.stat().st_mtime < orphan_cutoff:
                        shutil.rmtree(directory, ignore_errors=True)
                except OSError:
                    pass
                continue
            try:
                payload = json.loads(meta.read_text(encoding="utf-8"))
                job = PdfJob(**payload)
            except (OSError, TypeError, ValueError, json.JSONDecodeError):
                try:
                    if directory.stat().st_mtime < orphan_cutoff:
                        shutil.rmtree(directory, ignore_errors=True)
                except OSError:
                    pass
                continue
            if job.status not in TERMINAL:
                job.status = "failed"
                job.error = "server restarted before the job completed"
                job.has_result = False
                job.updated = time.time()
                self._save(job)
            elif job.status == "completed" and not (directory / "result.pdf").is_file():
                job.status = "failed"
                job.error = "result file is missing"
                job.has_result = False
                job.updated = time.time()
                self._save(job)
            self._records[job.id] = job

    def _save(self, job: PdfJob) -> None:
        directory = self.root / job.id
        directory.mkdir(parents=True, exist_ok=True)
        target = directory / "meta.json"
        temporary = directory / "meta.json.tmp"
        temporary.write_text(
            json.dumps(asdict(job), ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        temporary.replace(target)

    def _prune(self) -> None:
        cutoff = time.time() - self.ttl_days * 86400 if self.ttl_days else 0.0
        with self._lock:
            ordered = sorted(self._records.values(), key=lambda job: job.created, reverse=True)
            keep = {job.id for job in ordered[: self.max_jobs]}
            remove = [
                job_id
                for job_id, job in self._records.items()
                if job.status in TERMINAL
                and (job_id not in keep or (cutoff and job.updated < cutoff))
            ]
            for job_id in remove:
                self._records.pop(job_id, None)
                self._events.pop(job_id, None)
                self._threads.pop(job_id, None)
        for job_id in remove:
            shutil.rmtree(self.root / job_id, ignore_errors=True)
