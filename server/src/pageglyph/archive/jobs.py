"""Background jobs for CBZ/ZIP/image-archive translation.

Mirrors the PDF job store pattern but processes image archives (CBZ, ZIP of
images) instead of PDFs. Each page is translated independently via the
existing pipeline.translate_image path, and results are re-packed into a new
archive preserving the original structure where possible.
"""

from __future__ import annotations

import contextlib
import io
import json
import logging
import os
import shutil
import threading
import time
import uuid
import zipfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from pageglyph.config import Settings
from pageglyph.core.jobs import JobCancelled, JobRejected
from pageglyph.image.io import ImageDecodeError, decode_image
from pageglyph.translate.base import TranslationCancelled

log = logging.getLogger(__name__)

TERMINAL = {"completed", "failed", "cancelled", "partial"}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".avif", ".tiff", ".tif"}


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
class ArchivePageResult:
    index: int
    name: str
    media_type: str
    boxes: int
    elapsed_ms: float
    success: bool
    error: str = ""


@dataclass
class ArchiveJob:
    id: str
    status: str
    created: float
    updated: float
    source_name: str = ""
    source_lang: str = "auto"
    target_lang: str = ""
    series_id: str = ""
    pages: int = 0
    done: int = 0
    boxes: int = 0
    failed_pages: int = 0
    error: str = ""
    has_result: bool = False
    has_pages: bool = False
    attempts: int = 0

    def to_dict(self, *, result_url: str = "", pages_url: str = "") -> dict[str, Any]:
        return {
            "id": self.id,
            "status": self.status,
            "progress": {"done": self.done, "total": self.pages},
            "pages": self.pages,
            "boxes": self.boxes,
            "failedPages": self.failed_pages,
            "error": self.error,
            "created": self.created,
            "updated": self.updated,
            "resultUrl": result_url or None,
            "pagesUrl": pages_url or None,
            "attempts": self.attempts,
        }


class ArchiveJobStore:
    def __init__(self, settings: Settings, *, max_jobs: int | None = None) -> None:
        # Reuse pdf job limits if archive-specific ones don't exist; fall back
        # to sensible defaults that match the PDF subsystem.
        self.root = settings.home / "jobs" / "archive"
        self.root.mkdir(parents=True, exist_ok=True)
        pdf_cfg = settings.pdf
        self.max_jobs = max(1, max_jobs or getattr(pdf_cfg, "job_max_jobs", 50))
        self.max_active = max(1, getattr(pdf_cfg, "job_max_active", 2))
        self.max_queued = max(0, getattr(pdf_cfg, "job_max_queued", 10))
        self.queue_timeout = max(1.0, getattr(pdf_cfg, "job_queue_timeout_s", 300.0))
        self.ttl_days = max(0.0, getattr(pdf_cfg, "job_ttl_days", 7.0))
        self._running = threading.BoundedSemaphore(self.max_active)
        self._lock = threading.Lock()
        self._records: dict[str, ArchiveJob] = {}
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
        series_id: str = "",
        source_name: str = "",
    ) -> ArchiveJob:
        job_id = uuid.uuid4().hex[:16]
        now = time.time()
        job = ArchiveJob(
            id=job_id,
            status="queued",
            created=now,
            updated=now,
            source_name=source_name,
            source_lang=source_lang,
            target_lang=target_lang,
            series_id=series_id,
        )
        event = threading.Event()
        with self._lock:
            if self._closed:
                raise JobRejected(
                    "archive", status=503, retry_after=5.0, reason="server is shutting down"
                )
            pending = sum(1 for item in self._records.values() if item.status not in TERMINAL)
            if pending >= self.max_active + self.max_queued:
                raise JobRejected(
                    "archive",
                    status=429,
                    retry_after=2.0,
                    reason="too many archive jobs queued",
                )
            self._records[job_id] = job
            self._events[job_id] = event
        directory = self.root / job_id
        try:
            directory.mkdir(parents=True, exist_ok=True)
            (directory / "source.zip").write_bytes(data)
            with self._lock:
                self._save(job)
        except OSError as exc:
            with self._lock:
                self._records.pop(job_id, None)
                self._events.pop(job_id, None)
            shutil.rmtree(directory, ignore_errors=True)
            raise RuntimeError(f"could not store archive job: {exc}") from exc
        thread = threading.Thread(
            target=self._run,
            args=(job_id, data, pipeline, settings, event),
            name=f"pageglyph-archive-{job_id}",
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
            raise RuntimeError(f"could not start archive job: {exc}") from exc
        log.info("job.created job_id=%s type=archive status=queued", job_id)
        return job

    def get(self, job_id: str) -> ArchiveJob | None:
        with self._lock:
            return self._records.get(job_id)

    def list(self) -> list[ArchiveJob]:
        self._prune()
        with self._lock:
            return sorted(self._records.values(), key=lambda j: j.created, reverse=True)

    def read_result(self, job_id: str) -> bytes | None:
        self._prune()
        with self._lock:
            job = self._records.get(job_id)
            if job is None or job.status != "completed" or not job.has_result:
                return None
            path = self.root / job_id / "result.zip"
            try:
                return path.read_bytes()
            except OSError:
                return None

    def read_page(self, job_id: str, page_index: int, side: str) -> tuple[bytes, str] | None:
        """Return (image_bytes, media_type) for a single page.

        ``side`` must be ``"original"`` or ``"translated"``.  Returns ``None``
        when the job does not exist, has no retained pages, or the requested
        image file is missing.
        """
        self._prune()
        with self._lock:
            job = self._records.get(job_id)
            if job is None or not getattr(job, "has_pages", False):
                return None
            if job.status not in {"completed", "partial"}:
                return None
        work_dir = self.root / job_id
        if side == "original":
            extracted_dir = work_dir / "extracted"
            # Find the file by index – entries are sorted alphabetically during
            # extraction so we reconstruct the same order here.
            try:
                entries = sorted(
                    p.relative_to(extracted_dir).as_posix()
                    for p in extracted_dir.rglob("*")
                    if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS
                )
            except OSError:
                return None
            if page_index < 0 or page_index >= len(entries):
                return None
            target = extracted_dir / entries[page_index]
            media = _guess_media_type(target.suffix)
        elif side == "translated":
            translated_dir = work_dir / "translated"
            # Translated files are named 0000.png / 0000.jpg etc.
            target_png = translated_dir / f"{page_index:04d}.png"
            target_jpg = translated_dir / f"{page_index:04d}.jpg"
            if target_png.is_file():
                target = target_png
                media = "image/png"
            elif target_jpg.is_file():
                target = target_jpg
                media = "image/jpeg"
            else:
                return None
        else:
            return None
        try:
            return target.read_bytes(), media
        except OSError:
            return None

    def list_pages(self, job_id: str) -> list[dict[str, Any]] | None:
        """Return per-page metadata for the side-by-side viewer."""
        self._prune()
        with self._lock:
            job = self._records.get(job_id)
            if job is None or not getattr(job, "has_pages", False):
                return None
            if job.status not in {"completed", "partial"}:
                return None
        completed = self._load_completed_pages(job_id)
        work_dir = self.root / job_id
        extracted_dir = work_dir / "extracted"
        try:
            entries = sorted(
                p.relative_to(extracted_dir).as_posix()
                for p in extracted_dir.rglob("*")
                if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS
            )
        except OSError:
            return None
        pages: list[dict[str, Any]] = []
        for idx, name in enumerate(entries):
            info = completed.get(idx)
            pages.append(
                {
                    "index": idx,
                    "name": name,
                    "success": info.success if info else False,
                    "boxes": info.boxes if info else 0,
                    "error": info.error if info else "",
                    "originalUrl": f"/api/v1/translate/archive/jobs/{job_id}/pages/{idx}/original",
                    "translatedUrl": f"/api/v1/translate/archive/jobs/{job_id}/pages/{idx}/translated",
                }
            )
        return pages

    def cancel(self, job_id: str) -> ArchiveJob | None:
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

    def remove(self, job_id: str) -> ArchiveJob | None:
        with self._lock:
            job = self._records.get(job_id)
            if job is None or job.status not in TERMINAL:
                return job
            self._records.pop(job_id, None)
            self._events.pop(job_id, None)
            self._threads.pop(job_id, None)
        shutil.rmtree(self.root / job_id, ignore_errors=True)
        return job

    def resume(self, job_id: str, pipeline: Any, settings: Settings) -> ArchiveJob | None:
        source = self.root / job_id / "source.zip"
        job = self.get(job_id)
        if job is None or job.status not in {"failed", "cancelled"}:
            return job
        if not source.is_file():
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
            name=f"pageglyph-archive-{job_id}",
            daemon=True,
        )
        with self._lock:
            self._threads[job_id] = thread
        thread.start()
        return current

    def shutdown(self, timeout: float = 10.0) -> None:
        with self._lock:
            self._closed = True
            events = list(self._events.values())
            threads = list(self._threads.values())
            pending = [j for j in self._records.values() if j.status not in TERMINAL]
        for event in events:
            event.set()
        deadline = time.monotonic() + max(0.0, timeout)
        for thread in threads:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            thread.join(timeout=remaining)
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
                self._finish(job_id, "failed", error="archive job queue wait timed out")
                return
            if self._running.acquire(timeout=min(0.1, remaining)):
                break
        try:
            self._execute(job_id, data, pipeline, settings, event)
        except Exception as exc:
            log.exception("Archive job worker failed for %s", job_id)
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
        log.info("job.running job_id=%s type=archive", job_id)

        # Extract images from the uploaded archive.
        work_dir = self.root / job_id
        extracted_dir = work_dir / "extracted"
        try:
            entries = _extract_archive_images(data, extracted_dir)
        except Exception as exc:
            self._finish(job_id, "failed", error=f"could not extract archive: {exc}")
            return

        if not entries:
            self._finish(job_id, "failed", error="no supported images found in archive")
            return

        total = len(entries)
        completed_pages = self._load_completed_pages(job_id)
        results: list[ArchivePageResult] = list(completed_pages.values())
        done_count = len(results)
        boxes_count = sum(r.boxes for r in results)
        failed_count = sum(1 for r in results if not r.success)

        def progress(done: int, total_pages: int) -> None:
            with self._lock:
                job.done = done
                job.pages = total_pages
                job.updated = time.time()
                try:
                    self._save(job)
                except OSError as exc:
                    log.warning("could not persist archive job progress: %s", exc)

        progress(done_count, total)

        for idx, entry in enumerate(entries):
            if event.is_set():
                self._finish(job_id, "cancelled")
                return
            if idx in completed_pages:
                continue
            image_path = extracted_dir / entry
            try:
                raw = image_path.read_bytes()
                decoded = decode_image(raw)
                page_result = pipeline.translate_image(
                    decoded,
                    source_lang=job.source_lang,
                    target_lang=job.target_lang,
                    series_id=job.series_id,
                    cancel_event=event,
                )
                # PageResult.image is already encoded bytes; preserve as-is.
                out_bytes = page_result.image
                out_media = page_result.media_type or "image/png"
                page_info = ArchivePageResult(
                    index=idx,
                    name=entry,
                    media_type=out_media,
                    boxes=len(page_result.groups),
                    elapsed_ms=page_result.elapsed_ms,
                    success=True,
                )
                # Store translated image for final packing.
                out_dir = work_dir / "translated"
                out_dir.mkdir(parents=True, exist_ok=True)
                ext = ".png" if "png" in out_media else ".jpg"
                out_name = f"{idx:04d}{ext}"
                (out_dir / out_name).write_bytes(out_bytes)
                boxes_count += page_info.boxes
            except (TranslationCancelled, JobCancelled):
                self._finish(job_id, "cancelled")
                return
            except ImageDecodeError as exc:
                page_info = ArchivePageResult(
                    index=idx,
                    name=entry,
                    media_type="",
                    boxes=0,
                    elapsed_ms=0.0,
                    success=False,
                    error=str(exc),
                )
                failed_count += 1
            except Exception as exc:
                log.warning("archive page %s failed: %s", entry, exc)
                page_info = ArchivePageResult(
                    index=idx,
                    name=entry,
                    media_type="",
                    boxes=0,
                    elapsed_ms=0.0,
                    success=False,
                    error=str(exc),
                )
                failed_count += 1

            results.append(page_info)
            done_count += 1
            self._store_completed_page(job_id, page_info)
            progress(done_count, total)

        # Pack results into output ZIP.
        result_path = work_dir / "result.zip"
        try:
            _pack_result_archive(result_path, entries, work_dir / "translated", results)
        except OSError as exc:
            self._finish(job_id, "failed", error=f"could not write result archive: {exc}")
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
                current.pages = total
                current.done = total
                current.boxes = boxes_count
                current.failed_pages = failed_count
                current.status = (
                    "partial"
                    if failed_count > 0 and failed_count < total
                    else ("failed" if failed_count == total else "completed")
                )
                current.has_result = True
                current.has_pages = True
                current.updated = time.time()
                self._save(current)
                discard = False
        if discard:
            log.info("job.finished job_id=%s type=archive status=cancelled", job_id)
            result_path.unlink(missing_ok=True)
            return
        log.info(
            "job.finished job_id=%s type=archive status=%s pages=%d boxes=%d failed_pages=%d",
            job_id,
            current.status,
            total,
            boxes_count,
            failed_count,
        )
        # Keep extracted/ and translated/ for the side-by-side comparison view.
        # Only remove the pages checkpoint directory (progress metadata).
        shutil.rmtree(work_dir / "pages", ignore_errors=True)
        self._prune()

    # -- persistence ---------------------------------------------------
    def _load_completed_pages(self, job_id: str) -> dict[int, ArchivePageResult]:
        pages_dir = self.root / job_id / "pages"
        meta_path = pages_dir / "pages.json"
        if not meta_path.is_file():
            return {}
        try:
            entries = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        completed: dict[int, ArchivePageResult] = {}
        if not isinstance(entries, list):
            return {}
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            try:
                completed[int(entry["index"])] = ArchivePageResult(
                    index=int(entry["index"]),
                    name=str(entry.get("name", "")),
                    media_type=str(entry.get("media_type", "")),
                    boxes=int(entry.get("boxes", 0)),
                    elapsed_ms=float(entry.get("elapsed_ms", 0.0)),
                    success=bool(entry.get("success", False)),
                    error=str(entry.get("error", "")),
                )
            except (KeyError, TypeError, ValueError):
                continue
        return completed

    def _store_completed_page(self, job_id: str, page: ArchivePageResult) -> None:
        pages_dir = self.root / job_id / "pages"
        try:
            pages_dir.mkdir(parents=True, exist_ok=True)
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
                    "name": page.name,
                    "media_type": page.media_type,
                    "boxes": page.boxes,
                    "elapsed_ms": page.elapsed_ms,
                    "success": page.success,
                    "error": page.error,
                }
            )
            entries.sort(key=lambda e: int(e.get("index", 0)))
            meta_tmp = pages_dir / ".pages.json.tmp"
            with meta_tmp.open("w", encoding="utf-8") as handle:
                handle.write(json.dumps(entries, ensure_ascii=False))
                handle.flush()
                os.fsync(handle.fileno())
            meta_tmp.replace(meta_path)
            _fsync_dir(pages_dir)
        except OSError as exc:
            log.warning("could not checkpoint archive page %s: %s", page.index, exc)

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
                log.warning("could not persist archive job finish: %s", exc)
        log.info("job.finished job_id=%s type=archive status=%s", job_id, final_status)
        result = self.root / job_id / "result.zip"
        if result.exists():
            result.unlink(missing_ok=True)
        self._prune()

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
                job = ArchiveJob(**payload)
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
            elif job.status == "completed" and not (directory / "result.zip").is_file():
                job.status = "failed"
                job.error = "result file is missing"
                job.has_result = False
                job.updated = time.time()
                self._save(job)
            self._records[job.id] = job

    def _save(self, job: ArchiveJob) -> None:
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
            ordered = sorted(self._records.values(), key=lambda j: j.created, reverse=True)
            keep = {j.id for j in ordered[: self.max_jobs]}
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


# -- helpers ------------------------------------------------------------


_MAX_EXTRACT_ENTRIES = 1000
_MAX_EXTRACT_MB = 400  # uncompressed ceiling (10× default upload limit)


def _extract_archive_images(data: bytes, dest: Path) -> list[str]:
    """Extract supported images from a ZIP/CBZ archive into dest.

    Returns a sorted list of relative filenames (preserving subdirectory
    structure) that were successfully extracted. Non-image files and macOS
    metadata (__MACOSX, .DS_Store) are silently skipped.

    Security guards:
    - Path traversal: every resolved target must stay inside *dest*.
    - Decompression bomb: cumulative uncompressed size capped at
      ``_MAX_EXTRACT_MB``.
    - Entry count: archives with more than ``_MAX_EXTRACT_ENTRIES`` members
      are rejected.
    - Symlinks: symbolic-link entries are skipped.
    """
    dest.mkdir(parents=True, exist_ok=True)
    dest_resolved = dest.resolve()
    extracted: list[str] = []
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            names = sorted(zf.namelist())
            if len(names) > _MAX_EXTRACT_ENTRIES:
                raise ValueError(
                    f"archive contains too many entries ({len(names)} > {_MAX_EXTRACT_ENTRIES})"
                )
            total_bytes = 0
            for name in names:
                if name.startswith("__MACOSX/") or name.endswith("/.DS_Store"):
                    continue
                if name.endswith("/"):
                    continue
                suffix = Path(name).suffix.lower()
                if suffix not in IMAGE_EXTENSIONS:
                    continue
                info = zf.getinfo(name)
                # Skip symbolic links (external_attr high byte encodes mode).
                if (info.external_attr >> 16) & 0o120000 == 0o120000:
                    continue
                total_bytes += info.file_size
                if total_bytes > _MAX_EXTRACT_MB * 1024 * 1024:
                    raise ValueError(f"uncompressed size exceeds limit ({_MAX_EXTRACT_MB} MB)")
                target = dest / name
                if not target.resolve().is_relative_to(dest_resolved):
                    raise ValueError(f"path traversal detected: {name}")
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(name) as src, target.open("wb") as dst:
                    shutil.copyfileobj(src, dst)
                extracted.append(name)
    except zipfile.BadZipFile as exc:
        raise ValueError(f"invalid or corrupt archive: {exc}") from exc
    return extracted


def _pack_result_archive(
    output: Path,
    original_names: list[str],
    translated_dir: Path,
    results: list[ArchivePageResult],
) -> None:
    """Create the output ZIP containing translated images and a manifest."""
    tmp = output.with_suffix(".zip.tmp")
    result_map = {r.index: r for r in results}
    with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for idx, name in enumerate(original_names):
            page = result_map.get(idx)
            if page is None or not page.success:
                continue
            # Try both extensions since the worker preserves original format.
            translated_path = translated_dir / f"{idx:04d}.png"
            if not translated_path.is_file():
                translated_path = translated_dir / f"{idx:04d}.jpg"
            if translated_path.is_file():
                arcname = str(Path(name).with_suffix(translated_path.suffix))
                zf.write(translated_path, arcname)
        # Write manifest for programmatic consumers.
        manifest = [
            {
                "original": name,
                "translated": str(Path(name).with_suffix(".png")),
                "success": result_map[idx].success if idx in result_map else False,
                "boxes": result_map[idx].boxes if idx in result_map else 0,
                "error": result_map[idx].error if idx in result_map else "",
            }
            for idx, name in enumerate(original_names)
        ]
        zf.writestr("results.json", json.dumps(manifest, ensure_ascii=False, indent=2))
    tmp.replace(output)


def _guess_media_type(suffix: str) -> str:
    """Return a MIME type for common image suffixes."""
    mapping = {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
        ".bmp": "image/bmp",
        ".gif": "image/gif",
        ".avif": "image/avif",
        ".tiff": "image/tiff",
        ".tif": "image/tiff",
    }
    return mapping.get(suffix.lower(), "application/octet-stream")
