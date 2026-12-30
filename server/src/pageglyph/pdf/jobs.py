"""Durable background jobs for scanned PDF translation.

Jobs are request-created but run outside the HTTP request. Metadata and results
live under the PageGlyph home directory so a finished job survives a restart.
A job that was running when the server stopped is marked failed explicitly; it
is never reported as complete.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import shutil
import threading
import time
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from pageglyph.config import Settings
from pageglyph.core.jobs import JobCancelled, JobRejected
from pageglyph.pdf.translate import PdfPageResult, translate_pdf
from pageglyph.translate.base import TranslationCancelled

log = logging.getLogger(__name__)

TERMINAL = {"completed", "failed", "cancelled", "partial"}


def _fsync_dir(path: Path) -> None:
    try:
        fd = os.open(path, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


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
            "sourceName": self.source_name,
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
        self._closed = False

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
            if self._closed:
                raise JobRejected(
                    "pdf", status=503, retry_after=5.0, reason="server is shutting down"
                )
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
        try:
            thread.start()
        except RuntimeError as exc:
            with self._lock:
                self._records.pop(job_id, None)
                self._events.pop(job_id, None)
                self._threads.pop(job_id, None)
            shutil.rmtree(directory, ignore_errors=True)
            raise RuntimeError(f"could not start PDF job: {exc}") from exc
        log.info("job.created job_id=%s type=pdf status=queued", job_id)
        return job

    def get(self, job_id: str) -> PdfJob | None:
        with self._lock:
            return self._records.get(job_id)

    def list(self) -> list[PdfJob]:
        self._prune()
        with self._lock:
            return sorted(self._records.values(), key=lambda job: job.created, reverse=True)

    def result_path(self, job_id: str) -> Path | None:
        self._prune()
        job = self.get(job_id)
        if job is None or job.status != "completed" or not job.has_result:
            return None
        path = self.root / job_id / "result.pdf"
        return path if path.is_file() else None

    def read_result(self, job_id: str) -> bytes | None:
        """Read a completed result while holding the lock.

        The route serves these bytes, so a concurrent delete/prune cannot turn
        a checked path into a 500 between check and open.
        """
        self._prune()
        with self._lock:
            job = self._records.get(job_id)
            if job is None or job.status != "completed" or not job.has_result:
                return None
            path = self.root / job_id / "result.pdf"
            try:
                return path.read_bytes()
            except OSError:
                return None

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

    def shutdown(self, timeout: float = 10.0) -> None:
        with self._lock:
            self._closed = True
            events = list(self._events.values())
            threads = list(self._threads.values())
            pending = [job for job in self._records.values() if job.status not in TERMINAL]
        for event in events:
            event.set()
        deadline = time.monotonic() + max(0.0, timeout)
        for thread in threads:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            thread.join(timeout=remaining)
        # Workers still running after the deadline cannot be killed (native
        # calls); mark them failed explicitly so a later completion cannot
        # publish a result through a closing pipeline. Daemon threads exit
        # with the process.
        with self._lock:
            for job in pending:
                current = self._records.get(job.id)
                if current is not None and current.status not in TERMINAL:
                    current.status = "failed"
                    current.error = "server shut down before the job completed"
                    current.has_result = False
                    current.updated = time.time()
                    with contextlib.suppress(OSError):
                        self._save(current)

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
        except Exception as exc:  # persistence/thread failures must not strand the job
            log.exception("PDF job worker failed for %s", job_id)
            self._finish(job_id, "failed", error=str(exc))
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
        log.info("job.running job_id=%s type=pdf", job_id)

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
                completed_pages=self._load_completed_pages(job_id),
                on_page=lambda page: self._store_completed_page(job_id, page),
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
            temporary = directory / "result.pdf.tmp"
            with temporary.open("wb") as handle:
                handle.write(output)
                handle.flush()
                os.fsync(handle.fileno())
            temporary.replace(result)
            _fsync_dir(directory)
        except OSError as exc:
            self._finish(job_id, "failed", error=f"could not write result: {exc}")
            return
        with self._lock:
            current = self._records.get(job_id)
            if current is None:
                return
            if (
                event.is_set()
                or current.status in {"cancelling", "cancelled"}
                or current.status in TERMINAL
            ):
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
            log.info("job.finished job_id=%s type=pdf status=cancelled", job_id)
            result.unlink(missing_ok=True)
            return
        log.info(
            "job.finished job_id=%s type=pdf status=completed pages=%d boxes=%d",
            job_id,
            len(pages),
            sum(p.boxes for p in pages),
        )
        shutil.rmtree(directory / "pages", ignore_errors=True)
        self._prune()

    def resume(self, job_id: str, pipeline: Any, settings: Settings) -> PdfJob | None:
        """Restart a failed/cancelled job, reusing checkpointed pages."""
        source = self.root / job_id / "source.pdf"
        job = self.get(job_id)
        if job is None or job.status not in {"failed", "cancelled"}:
            return job
        data = source.read_bytes()
        event = threading.Event()
        with self._lock:
            current = self._records.get(job_id)
            if current is None or current.status not in {"failed", "cancelled"}:
                return current
            current.status = "queued"
            current.error = ""
            current.has_result = False
            current.updated = time.time()
            self._events[job_id] = event
            self._save(current)
        thread = threading.Thread(
            target=self._run,
            args=(job_id, data, pipeline, settings, event),
            name=f"pageglyph-pdf-{job_id}",
            daemon=True,
        )
        with self._lock:
            self._threads[job_id] = thread
        thread.start()
        return current

    def _load_completed_pages(self, job_id: str) -> dict[int, PdfPageResult]:
        pages_dir = self.root / job_id / "pages"
        meta_path = pages_dir / "pages.json"
        if not meta_path.is_file():
            return {}
        try:
            entries = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        completed: dict[int, PdfPageResult] = {}
        if not isinstance(entries, list):
            return {}
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            try:
                index = int(entry["index"])
                image = (pages_dir / f"{index:04d}.jpg").read_bytes()
                completed[index] = PdfPageResult(
                    index=index,
                    image=image,
                    media_type=str(entry.get("media_type") or "image/jpeg"),
                    boxes=int(entry.get("boxes") or 0),
                    elapsed_ms=float(entry.get("elapsed_ms") or 0.0),
                )
            except (KeyError, OSError, TypeError, ValueError):
                continue
        return completed

    def _store_completed_page(self, job_id: str, page: PdfPageResult) -> None:
        pages_dir = self.root / job_id / "pages"
        try:
            pages_dir.mkdir(parents=True, exist_ok=True)
            target = pages_dir / f"{page.index:04d}.jpg"
            temporary = pages_dir / f".{page.index:04d}.tmp"
            with temporary.open("wb") as handle:
                handle.write(page.image)
                handle.flush()
                os.fsync(handle.fileno())
            temporary.replace(target)
            _fsync_dir(pages_dir)
            meta_path = pages_dir / "pages.json"
            entries: list[dict[str, Any]] = []
            if meta_path.is_file():
                try:
                    loaded = json.loads(meta_path.read_text(encoding="utf-8"))
                    if isinstance(loaded, list):
                        entries = [e for e in loaded if isinstance(e, dict)]
                except (OSError, ValueError):
                    entries = []
            entries = [e for e in entries if e.get("index") != page.index]
            entries.append(
                {
                    "index": page.index,
                    "media_type": page.media_type,
                    "boxes": page.boxes,
                    "elapsed_ms": page.elapsed_ms,
                }
            )
            entries.sort(key=lambda e: int(e.get("index") or 0))
            meta_tmp = pages_dir / ".pages.json.tmp"
            with meta_tmp.open("w", encoding="utf-8") as handle:
                handle.write(json.dumps(entries, ensure_ascii=False))
                handle.flush()
                os.fsync(handle.fileno())
            meta_tmp.replace(meta_path)
            _fsync_dir(pages_dir)
        except OSError as exc:
            log.warning("could not checkpoint PDF page %s: %s", page.index, exc)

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
        log.info("job.finished job_id=%s type=pdf status=%s", job_id, final_status)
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
        with temporary.open("w", encoding="utf-8") as handle:
            handle.write(json.dumps(asdict(job), ensure_ascii=False, indent=2) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        temporary.replace(target)
        _fsync_dir(directory)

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
