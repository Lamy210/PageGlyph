"""Bounded, cancellable stage execution for OCR, translation and rendering.

PageGlyph is a single-user local server, but a browser extension, the web UI and
a PDF job can arrive at the same time.  Each heavy stage gets a small semaphore
and a bounded waiter queue; excess work is rejected instead of piling up.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

from pageglyph.config import JobsSettings

log = logging.getLogger(__name__)


class JobRejected(RuntimeError):
    """The scheduler refused work: too many waiters or a queue timeout."""

    def __init__(
        self,
        stage: str,
        *,
        status: int = 429,
        retry_after: float = 1.0,
        reason: str = "busy",
    ) -> None:
        super().__init__(f"{stage} is busy: {reason}")
        self.stage = stage
        self.status = status
        self.retry_after = max(1.0, retry_after)
        self.reason = reason


class JobCancelled(RuntimeError):
    """A queued or running stage observed a cancellation request."""

    def __init__(self, stage: str) -> None:
        super().__init__(f"{stage} cancelled")
        self.stage = stage


@dataclass
class StageStats:
    name: str
    limit: int
    active: int = 0
    waiting: int = 0
    max_waiting: int = 0
    completed: int = 0
    failed: int = 0
    cancelled: int = 0
    rejected: int = 0
    wait_seconds: float = 0.0
    wait_samples: int = 0

    def to_dict(self) -> dict[str, Any]:
        average = self.wait_seconds / self.wait_samples if self.wait_samples else 0.0
        return {
            "limit": self.limit,
            "active": self.active,
            "waiting": self.waiting,
            "maxWaiting": self.max_waiting,
            "completed": self.completed,
            "failed": self.failed,
            "cancelled": self.cancelled,
            "rejected": self.rejected,
            "avgWaitMs": round(average * 1000, 1),
        }


@dataclass
class _Limiter:
    name: str
    limit: int
    max_waiters: int
    _semaphore: threading.BoundedSemaphore = field(init=False, repr=False)
    _lock: threading.Lock = field(init=False, repr=False)
    _stats: StageStats = field(init=False)

    def __post_init__(self) -> None:
        self._semaphore = threading.BoundedSemaphore(max(1, self.limit))
        self._lock = threading.Lock()
        self._stats = StageStats(name=self.name, limit=max(1, self.limit))

    @contextmanager
    def slot(
        self,
        timeout: float,
        cancel_event: threading.Event | None = None,
        job_id: str = "",
    ) -> Iterator[None]:
        with self._lock:
            if self._stats.waiting >= self.max_waiters:
                self._stats.rejected += 1
                log.info(
                    "job stage",
                    extra={"job_id": job_id, "stage": self.name, "state": "rejected"},
                )
                raise JobRejected(
                    self.name,
                    status=429,
                    retry_after=1.0,
                    reason="too many queued jobs",
                )
            self._stats.waiting += 1
            self._stats.max_waiting = max(self._stats.max_waiting, self._stats.waiting)
        log.info(
            "job stage",
            extra={"job_id": job_id, "stage": self.name, "state": "queued"},
        )
        acquired = False
        started = time.monotonic()
        try:
            while True:
                if cancel_event is not None and cancel_event.is_set():
                    with self._lock:
                        self._stats.cancelled += 1
                    log.info(
                        "job stage",
                        extra={"job_id": job_id, "stage": self.name, "state": "cancelled"},
                    )
                    raise JobCancelled(self.name)
                remaining = timeout - (time.monotonic() - started)
                if remaining <= 0:
                    with self._lock:
                        self._stats.rejected += 1
                    log.info(
                        "job stage",
                        extra={"job_id": job_id, "stage": self.name, "state": "rejected"},
                    )
                    raise JobRejected(
                        self.name,
                        status=503,
                        retry_after=max(1.0, timeout),
                        reason="queue wait timed out",
                    )
                if self._semaphore.acquire(timeout=min(0.1, remaining)):
                    acquired = True
                    break
        finally:
            with self._lock:
                self._stats.waiting -= 1
                if acquired:
                    self._stats.active += 1
                    self._stats.wait_seconds += time.monotonic() - started
                    self._stats.wait_samples += 1
        log.info(
            "job stage",
            extra={"job_id": job_id, "stage": self.name, "state": "started"},
        )
        try:
            yield
        except BaseException:
            with self._lock:
                self._stats.failed += 1
            log.info(
                "job stage",
                extra={"job_id": job_id, "stage": self.name, "state": "failed"},
            )
            raise
        else:
            with self._lock:
                self._stats.completed += 1
            log.info(
                "job stage",
                extra={"job_id": job_id, "stage": self.name, "state": "completed"},
            )
        finally:
            with self._lock:
                self._stats.active = max(0, self._stats.active - 1)
            self._semaphore.release()

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return self._stats.to_dict()


class JobScheduler:
    def __init__(self, settings: JobsSettings) -> None:
        self.enabled = settings.enabled
        self.queue_timeout_s = max(0.1, settings.queue_timeout_s)
        self._limiters = {
            "ocr": _Limiter("ocr", settings.ocr_concurrency, settings.max_waiters),
            "translate": _Limiter(
                "translate", settings.translate_concurrency, settings.max_waiters
            ),
            "render": _Limiter("render", settings.render_concurrency, settings.max_waiters),
        }

    @contextmanager
    def stage(
        self,
        name: str,
        *,
        cancel_event: threading.Event | None = None,
        job_id: str = "",
    ) -> Iterator[None]:
        limiter = self._limiters.get(name)
        if limiter is None or not self.enabled:
            yield
            return
        with limiter.slot(self.queue_timeout_s, cancel_event=cancel_event, job_id=job_id):
            yield

    def snapshot(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "queueTimeoutS": self.queue_timeout_s,
            "stages": {name: limiter.snapshot() for name, limiter in self._limiters.items()},
        }

    def prometheus(self) -> str:
        lines: list[str] = []
        for name, limiter in self._limiters.items():
            stats = limiter.snapshot()
            for metric, key in (
                ("active", "active"),
                ("queued", "waiting"),
                ("completed", "completed"),
                ("failed", "failed"),
                ("cancelled", "cancelled"),
                ("rejected", "rejected"),
            ):
                lines.append(f"# TYPE pageglyph_jobs_{metric} gauge")
                lines.append(f'pageglyph_jobs_{metric}{{stage="{name}"}} {stats[key]}')
        return "\n".join(lines) + ("\n" if lines else "")
