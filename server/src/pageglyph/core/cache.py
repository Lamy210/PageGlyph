"""SQLite cache for OCR, translations and rendered images.

The cache never leaves the machine.  Keys are SHA-256 digests, so the database
itself does not expose filenames.  Source text is stored so that translation
can be reused; users can disable caching or delete the database at any time.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import statistics
import threading
import time
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path

from pageglyph.core.types import OcrResult, TextLine

SCHEMA = """
CREATE TABLE IF NOT EXISTS translations (
    key TEXT PRIMARY KEY,
    engine TEXT NOT NULL,
    model TEXT NOT NULL,
    source_lang TEXT NOT NULL,
    target_lang TEXT NOT NULL,
    source TEXT NOT NULL,
    translated TEXT NOT NULL,
    created REAL NOT NULL,
    hits INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_translations_created ON translations(created);

CREATE TABLE IF NOT EXISTS ocr (
    key TEXT PRIMARY KEY,
    engine TEXT NOT NULL,
    payload TEXT NOT NULL,
    created REAL NOT NULL,
    hits INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS page_stats (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created REAL NOT NULL,
    kind TEXT NOT NULL,
    pages INTEGER NOT NULL,
    seconds_per_page REAL NOT NULL,
    engine TEXT NOT NULL DEFAULT '',
    model TEXT NOT NULL DEFAULT '',
    success INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX IF NOT EXISTS idx_page_stats_created ON page_stats(created);

CREATE TABLE IF NOT EXISTS images (
    key TEXT PRIMARY KEY,
    media_type TEXT NOT NULL,
    payload BLOB NOT NULL,
    meta TEXT NOT NULL DEFAULT '',
    created REAL NOT NULL,
    hits INTEGER NOT NULL DEFAULT 0
);
"""


def digest(*parts: object) -> str:
    hasher = hashlib.sha256()
    for part in parts:
        if isinstance(part, bytes):
            hasher.update(part)
        else:
            hasher.update(str(part).encode("utf-8", "replace"))
        hasher.update(b"\x1f")
    return hasher.hexdigest()


class Cache:
    def __init__(
        self,
        path: Path,
        *,
        enabled: bool = True,
        ttl_days: int = 0,
        max_entries: int = 0,
        max_ocr_entries: int = 0,
        max_image_entries: int = 0,
        max_page_stats_entries: int = 0,
    ) -> None:
        self.path = path
        self.enabled = enabled
        self.ttl_days = ttl_days
        #: Per-table entry caps; 0 means unlimited.  Oldest rows are evicted
        #: first so a long-running instance cannot fill the disk without bound.
        self.max_entries = max_entries
        self.max_ocr_entries = max_ocr_entries
        self.max_image_entries = max_image_entries
        self.max_page_stats_entries = max_page_stats_entries
        self._local = threading.local()
        if enabled:
            path.parent.mkdir(parents=True, exist_ok=True)
            with self.connection() as conn:
                conn.executescript(SCHEMA)
                columns = {row[1] for row in conn.execute("PRAGMA table_info(images)")}
                if "meta" not in columns:
                    conn.execute("ALTER TABLE images ADD COLUMN meta TEXT NOT NULL DEFAULT ''")
                conn.commit()

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        """Commit all statements in the block together, or roll all of them back."""
        conn = self.connection()
        try:
            yield conn
        except BaseException:
            conn.rollback()
            raise
        conn.commit()

    def connection(self) -> sqlite3.Connection:
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = sqlite3.connect(self.path, timeout=30, check_same_thread=False)
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            self._local.conn = conn
        return conn

    # -- translations -------------------------------------------------
    def get_translations(
        self,
        engine: str,
        model: str,
        source_lang: str,
        target_lang: str,
        texts: Iterable[str],
        variant: str = "",
    ) -> dict[str, str]:
        if not self.enabled:
            return {}
        text_list = list(texts)
        if not text_list:
            return {}
        found: dict[str, str] = {}
        with self._transaction() as conn:
            for text in text_list:
                key = digest("t", engine, model, source_lang, target_lang, variant, text)
                row = conn.execute(
                    "SELECT translated FROM translations WHERE key = ?", (key,)
                ).fetchone()
                if row:
                    found[text] = row[0]
                    conn.execute("UPDATE translations SET hits = hits + 1 WHERE key = ?", (key,))
        return found

    def put_translations(
        self,
        engine: str,
        model: str,
        source_lang: str,
        target_lang: str,
        pairs: dict[str, str],
        variant: str = "",
    ) -> None:
        if not self.enabled or not pairs:
            return
        now = time.time()
        rows = [
            (
                digest("t", engine, model, source_lang, target_lang, variant, source),
                engine,
                model,
                source_lang,
                target_lang,
                source,
                translated,
                now,
            )
            for source, translated in pairs.items()
        ]
        with self._transaction() as conn:
            conn.executemany(
                "INSERT INTO translations(key,engine,model,source_lang,target_lang,source,translated,created) "
                "VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(key) DO UPDATE SET translated=excluded.translated, created=excluded.created",
                rows,
            )
            self._trim("translations", self.max_entries)

    # -- OCR ----------------------------------------------------------
    def get_ocr(self, key: str) -> OcrResult | None:
        if not self.enabled:
            return None
        with self._transaction() as conn:
            row = conn.execute("SELECT payload FROM ocr WHERE key = ?", (key,)).fetchone()
            if not row:
                return None
            conn.execute("UPDATE ocr SET hits = hits + 1 WHERE key = ?", (key,))
        try:
            data = json.loads(row[0])
        except (TypeError, json.JSONDecodeError):
            return None
        lines = [
            TextLine(
                text=item["text"],
                rect=_rect(item["rect"]),
                polygon=[tuple(p) for p in item.get("polygon", [])],
                score=float(item.get("score", 1.0)),
                direction=item.get("direction", "horizontal"),
            )
            for item in data.get("lines", [])
        ]
        return OcrResult(lines=lines, engine=data.get("engine", "cache"), elapsed_ms=0.0)

    def put_ocr(self, key: str, result: OcrResult) -> None:
        if not self.enabled:
            return
        payload = json.dumps(
            {
                "engine": result.engine,
                "lines": [
                    {
                        "text": line.text,
                        "rect": [line.rect.x, line.rect.y, line.rect.width, line.rect.height],
                        "polygon": line.polygon,
                        "score": line.score,
                        "direction": line.direction,
                    }
                    for line in result.lines
                ],
            },
            ensure_ascii=False,
        )
        with self._transaction() as conn:
            conn.execute(
                "INSERT INTO ocr(key,engine,payload,created) VALUES(?,?,?,?) "
                "ON CONFLICT(key) DO UPDATE SET payload=excluded.payload, created=excluded.created",
                (key, result.engine, payload, time.time()),
            )
            self._trim("ocr", self.max_ocr_entries)

    # -- rendered images ---------------------------------------------
    def get_image(self, key: str) -> tuple[bytes, str, str] | None:
        if not self.enabled:
            return None
        with self._transaction() as conn:
            row = conn.execute(
                "SELECT payload, media_type, meta FROM images WHERE key = ?", (key,)
            ).fetchone()
            if not row:
                return None
            conn.execute("UPDATE images SET hits = hits + 1 WHERE key = ?", (key,))
        return bytes(row[0]), str(row[1]), str(row[2] or "")

    def put_image(self, key: str, payload: bytes, media_type: str, meta: str = "") -> None:
        if not self.enabled:
            return
        with self._transaction() as conn:
            conn.execute(
                "INSERT INTO images(key,media_type,payload,meta,created) VALUES(?,?,?,?,?) "
                "ON CONFLICT(key) DO UPDATE SET payload=excluded.payload, media_type=excluded.media_type, meta=excluded.meta, created=excluded.created",
                (key, media_type, payload, meta, time.time()),
            )
            self._trim("images", self.max_image_entries)

    # -- capacity -----------------------------------------------------
    def _trim(self, table: str, limit: int) -> None:
        """Evict the oldest rows when a table exceeds its configured cap.

        Must be called inside :meth:`_transaction` so eviction commits with the insert.
        """
        if not self.enabled or limit <= 0:
            return
        conn = self.connection()
        count = int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
        excess = count - limit
        if excess <= 0:
            return
        conn.execute(
            f"DELETE FROM {table} WHERE rowid IN "
            f"(SELECT rowid FROM {table} ORDER BY created ASC, rowid ASC LIMIT ?)",
            (excess,),
        )

    # -- page statistics ---------------------------------------------
    def record_page(
        self,
        *,
        kind: str,
        pages: int,
        seconds: float,
        engine: str = "",
        model: str = "",
        success: bool = True,
    ) -> None:
        if not self.enabled or pages <= 0 or seconds < 0:
            return
        with self._transaction() as conn:
            conn.execute(
                "INSERT INTO page_stats(created,kind,pages,seconds_per_page,engine,model,success) "
                "VALUES(?,?,?,?,?,?,?)",
                (time.time(), kind, pages, seconds / pages, engine, model, 1 if success else 0),
            )
            self._trim("page_stats", self.max_page_stats_entries)

    def page_stats(self, limit: int = 500) -> dict[str, object]:
        if not self.enabled:
            return {"pages": 0, "samples": 0, "avgSeconds": 0, "p50Seconds": 0, "maxSeconds": 0}
        conn = self.connection()
        rows = conn.execute(
            "SELECT pages, seconds_per_page FROM page_stats ORDER BY created DESC LIMIT ?",
            (limit,),
        ).fetchall()
        if not rows:
            return {"pages": 0, "samples": 0, "avgSeconds": 0, "p50Seconds": 0, "maxSeconds": 0}
        pages = sum(int(row[0]) for row in rows)
        per_page = sorted(float(row[1]) for row in rows)
        weighted = sum(int(row[0]) * float(row[1]) for row in rows) / max(1, pages)
        return {
            "pages": pages,
            "samples": len(rows),
            "avgSeconds": round(weighted, 2),
            "p50Seconds": round(float(statistics.median(per_page)), 2),
            "maxSeconds": round(per_page[-1], 2),
            "source": "sqlite",
        }

    # -- maintenance --------------------------------------------------
    def stats(self) -> dict[str, object]:
        if not self.enabled:
            return {"enabled": False}
        conn = self.connection()
        result: dict[str, object] = {"enabled": True, "path": str(self.path)}
        caps = {
            "translations": self.max_entries,
            "ocr": self.max_ocr_entries,
            "images": self.max_image_entries,
            "page_stats": self.max_page_stats_entries,
        }
        for table in ("translations", "ocr", "images"):
            row = conn.execute(f"SELECT COUNT(*), COALESCE(SUM(hits),0) FROM {table}").fetchone()
            result[table] = {"entries": int(row[0]), "hits": int(row[1]), "cap": caps[table]}
        row = conn.execute("SELECT COUNT(*) FROM page_stats").fetchone()
        result["page_stats"] = {"entries": int(row[0]), "cap": caps["page_stats"]}
        return result

    def prune(self, days: int | None = None) -> int:
        if not self.enabled:
            return 0
        ttl = self.ttl_days if days is None else days
        if ttl <= 0:
            return 0
        cutoff = time.time() - ttl * 86400
        removed = 0
        with self._transaction() as conn:
            for table in ("translations", "ocr", "images", "page_stats"):
                cursor = conn.execute(f"DELETE FROM {table} WHERE created < ?", (cutoff,))
                removed += cursor.rowcount
        return removed

    def clear(self) -> None:
        if not self.enabled:
            return
        with self._transaction() as conn:
            for table in ("translations", "ocr", "images", "page_stats"):
                conn.execute(f"DELETE FROM {table}")
        self.connection().execute("VACUUM")

    def close(self) -> None:
        conn = getattr(self._local, "conn", None)
        if conn is not None:
            conn.close()
            self._local.conn = None


def _rect(values: list[int]) -> Rect:  # noqa: F821 - imported lazily to avoid cycle
    from pageglyph.core.types import Rect

    return Rect(int(values[0]), int(values[1]), int(values[2]), int(values[3]))
