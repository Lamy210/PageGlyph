"""In-process request/job monitor for the local status dashboard.

This is deliberately small: PageGlyph is a single-user local server.  It keeps
the active translation stages, a short recent-history ring and counters so the
workbench can show "OCR → translate → render" progress without polling logs.
"""

from __future__ import annotations

import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from statistics import median
from typing import Any


@dataclass
class ActiveRequest:
    id: str
    kind: str
    started: float
    stage: str = "starting"
    progress: int = 0
    total: int = 0
    detail: str = ""
    meta: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        elapsed = (time.time() - self.started) * 1000
        return {
            "id": self.id,
            "kind": self.kind,
            "stage": self.stage,
            "progress": self.progress,
            "total": self.total,
            "elapsedMs": round(elapsed, 1),
            "elapsedSeconds": round(elapsed / 1000, 1),
            "detail": self.detail,
            "meta": dict(self.meta),
        }


@dataclass
class FinishedRequest:
    id: str
    kind: str
    started: float
    finished: float
    success: bool
    stage: str
    detail: str = ""
    summary: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "success": self.success,
            "stage": self.stage,
            "elapsedMs": round((self.finished - self.started) * 1000, 1),
            "finishedAt": self.finished,
            "detail": self.detail,
            "summary": dict(self.summary),
        }


class Monitor:
    def __init__(self, *, history: int = 20, store_previews: bool = True) -> None:
        self.started = time.time()
        self.store_previews = store_previews
        self._lock = threading.Lock()
        self._active: dict[str, ActiveRequest] = {}
        self._history: deque[FinishedRequest] = deque(maxlen=history)
        self._total = 0
        self._failed = 0
        self._cache_hits = 0
        self._page_count = 0
        self._page_seconds: list[float] = []

    def begin(self, kind: str, detail: str = "") -> str:
        request_id = uuid.uuid4().hex[:12]
        with self._lock:
            self._active[request_id] = ActiveRequest(
                id=request_id, kind=kind, started=time.time(), detail=detail
            )
            self._total += 1
        return request_id

    def progress(
        self,
        request_id: str | None,
        stage: str,
        *,
        done: int = 0,
        total: int = 0,
    ) -> None:
        if not request_id:
            return
        with self._lock:
            active = self._active.get(request_id)
            if active is None:
                return
            active.stage = stage
            active.progress = done
            active.total = total

    def update(self, request_id: str | None, **fields: Any) -> None:
        if not request_id:
            return
        with self._lock:
            active = self._active.get(request_id)
            if active is None:
                return
            for key, value in fields.items():
                if value is None:
                    continue
                if not self.store_previews and key in {"preview", "targets"}:
                    continue
                active.meta[key] = value

    def finish(
        self,
        request_id: str | None,
        *,
        success: bool,
        stage: str = "done",
        detail: str = "",
        summary: dict[str, Any] | None = None,
    ) -> None:
        if not request_id:
            return
        with self._lock:
            active = self._active.pop(request_id, None)
            if active is None:
                return
            if not success:
                self._failed += 1
            if summary and summary.get("cached"):
                self._cache_hits += 1
            pages = int((summary or {}).get("pages") or 0)
            if pages > 0 and not (summary or {}).get("cached"):
                self._page_count += pages
                self._page_seconds.append(max(0.0, time.time() - active.started) / pages)
                if len(self._page_seconds) > 1000:
                    del self._page_seconds[: len(self._page_seconds) - 1000]
            stored_summary = dict(summary or {})
            if not self.store_previews:
                stored_summary.pop("preview", None)
                stored_summary.pop("targets", None)
            self._history.appendleft(
                FinishedRequest(
                    id=request_id,
                    kind=active.kind,
                    started=active.started,
                    finished=time.time(),
                    success=success,
                    stage=stage,
                    detail=detail,
                    summary=stored_summary,
                )
            )

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            active = [item.to_dict() for item in self._active.values()]
            recent = [item.to_dict() for item in self._history]
            total, failed, cache_hits = self._total, self._failed, self._cache_hits
            page_count, page_seconds = self._page_count, list(self._page_seconds)
        page_seconds.sort()
        page_stats = {
            "pages": page_count,
            "samples": len(page_seconds),
            "avgSeconds": round(sum(page_seconds) / len(page_seconds), 2) if page_seconds else 0,
            "p50Seconds": round(float(median(page_seconds)), 2) if page_seconds else 0,
            "maxSeconds": round(page_seconds[-1], 2) if page_seconds else 0,
        }
        return {
            "uptimeSeconds": round(time.time() - self.started, 1),
            "active": active,
            "recent": recent,
            "counters": {
                "requests": total,
                "failed": failed,
                "cacheHits": cache_hits,
            },
            "pageStats": page_stats,
        }
