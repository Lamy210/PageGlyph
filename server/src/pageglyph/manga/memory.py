"""Glossary and translation memory backed by SQLite.

Provides persistent storage for:
- Term glossary (source -> target mappings with context)
- Translation memory (full segment translations with metadata)
- Character name tracking (for consistent character name translation)

Schema designed for manga translation workflow with support for
per-series/per-chapter scoping.
"""

from __future__ import annotations

import hashlib
import logging
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

_SCHEMA_VERSION = 1

_CREATE_TABLES = """
CREATE TABLE IF NOT EXISTS schema_version (
    version INTEGER PRIMARY KEY,
    applied_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS glossary (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,
    target TEXT NOT NULL,
    source_lang TEXT NOT NULL DEFAULT 'ja',
    target_lang TEXT NOT NULL DEFAULT 'en',
    category TEXT DEFAULT '',
    series_id TEXT DEFAULT '',
    notes TEXT DEFAULT '',
    priority INTEGER DEFAULT 0,
    created_at TEXT DEFAULT (datetime('now')),
    updated_at TEXT DEFAULT (datetime('now')),
    UNIQUE(source, source_lang, target_lang, series_id)
);

CREATE TABLE IF NOT EXISTS translation_memory (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_hash TEXT NOT NULL,
    source TEXT NOT NULL,
    target TEXT NOT NULL,
    source_lang TEXT NOT NULL DEFAULT 'ja',
    target_lang TEXT NOT NULL DEFAULT 'en',
    context TEXT DEFAULT '',
    series_id TEXT DEFAULT '',
    chapter_id TEXT DEFAULT '',
    text_type TEXT DEFAULT '',
    quality REAL DEFAULT 1.0,
    engine TEXT DEFAULT '',
    created_at TEXT DEFAULT (datetime('now')),
    hit_count INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS character_names (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    original TEXT NOT NULL,
    translated TEXT NOT NULL,
    series_id TEXT NOT NULL,
    aliases TEXT DEFAULT '[]',
    notes TEXT DEFAULT '',
    created_at TEXT DEFAULT (datetime('now')),
    UNIQUE(original, series_id)
);

CREATE INDEX IF NOT EXISTS idx_glossary_lookup
    ON glossary(source, source_lang, target_lang);
CREATE INDEX IF NOT EXISTS idx_tm_source_hash
    ON translation_memory(source_hash, source_lang, target_lang);
CREATE INDEX IF NOT EXISTS idx_tm_series
    ON translation_memory(series_id, chapter_id);
CREATE INDEX IF NOT EXISTS idx_char_series
    ON character_names(series_id);
"""


def _source_hash(text: str) -> str:
    """Stable hash for translation memory lookup."""
    normalized = text.strip().lower()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:16]


class GlossaryStore:
    """Thread-safe glossary storage with SQLite backend."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self._lock = threading.Lock()
        self._ensure_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=5.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    @contextmanager
    def _cursor(self) -> Iterator[sqlite3.Cursor]:
        with self._lock:
            conn = self._connect()
            try:
                yield conn.cursor()
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    def _ensure_schema(self) -> None:
        with self._cursor() as cur:
            cur.executescript(_CREATE_TABLES)
            cur.execute("SELECT version FROM schema_version LIMIT 1")
            row = cur.fetchone()
            if row is None:
                cur.execute(
                    "INSERT INTO schema_version (version) VALUES (?)",
                    (_SCHEMA_VERSION,),
                )

    def add_term(
        self,
        source: str,
        target: str,
        *,
        source_lang: str = "ja",
        target_lang: str = "en",
        category: str = "",
        series_id: str = "",
        notes: str = "",
        priority: int = 0,
    ) -> int:
        """Add or update a glossary term. Returns the term ID."""
        with self._cursor() as cur:
            cur.execute(
                """
                INSERT INTO glossary (source, target, source_lang, target_lang,
                                      category, series_id, notes, priority)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(source, source_lang, target_lang, series_id)
                DO UPDATE SET target=excluded.target, category=excluded.category,
                              notes=excluded.notes, priority=excluded.priority,
                              updated_at=datetime('now')
                """,
                (source, target, source_lang, target_lang, category, series_id, notes, priority),
            )
            return cur.lastrowid or 0

    def lookup(
        self,
        source: str,
        *,
        source_lang: str = "ja",
        target_lang: str = "en",
        series_id: str = "",
    ) -> list[dict[str, Any]]:
        """Look up glossary entries matching a source term."""
        with self._cursor() as cur:
            if series_id:
                cur.execute(
                    """
                    SELECT * FROM glossary
                    WHERE source = ? AND source_lang = ? AND target_lang = ?
                      AND (series_id = ? OR series_id = '')
                    ORDER BY priority DESC, LENGTH(series_id) DESC
                    """,
                    (source, source_lang, target_lang, series_id),
                )
            else:
                cur.execute(
                    """
                    SELECT * FROM glossary
                    WHERE source = ? AND source_lang = ? AND target_lang = ?
                    ORDER BY priority DESC
                    """,
                    (source, source_lang, target_lang),
                )
            return [dict(row) for row in cur.fetchall()]

    def get_all_terms(
        self,
        *,
        source_lang: str = "ja",
        target_lang: str = "en",
        series_id: str = "",
    ) -> dict[str, str]:
        """Get all glossary terms as a simple dict for translator injection."""
        with self._cursor() as cur:
            if series_id:
                cur.execute(
                    """
                    SELECT source, target FROM glossary
                    WHERE source_lang = ? AND target_lang = ?
                      AND (series_id = ? OR series_id = '')
                    ORDER BY priority DESC
                    """,
                    (source_lang, target_lang, series_id),
                )
            else:
                cur.execute(
                    "SELECT source, target FROM glossary WHERE source_lang = ? AND target_lang = ?",
                    (source_lang, target_lang),
                )
            return {row["source"]: row["target"] for row in cur.fetchall()}

    def delete_term(self, term_id: int) -> bool:
        """Delete a glossary term by ID."""
        with self._cursor() as cur:
            cur.execute("DELETE FROM glossary WHERE id = ?", (term_id,))
            return cur.rowcount > 0

    # ── Character name tracking ───────────────────────────────────────

    def add_character_name(
        self,
        original: str,
        translated: str,
        series_id: str,
        *,
        aliases: list[str] | None = None,
        notes: str = "",
    ) -> int:
        """Add or update a character name mapping for a series."""
        import json

        alias_json = json.dumps(aliases or [], ensure_ascii=False)
        with self._cursor() as cur:
            cur.execute(
                """
                INSERT INTO character_names (original, translated, series_id, aliases, notes)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(original, series_id)
                DO UPDATE SET translated=excluded.translated,
                              aliases=excluded.aliases,
                              notes=excluded.notes
                """,
                (original, translated, series_id, alias_json, notes),
            )
            return cur.lastrowid or 0

    def get_character_names(self, series_id: str) -> dict[str, str]:
        """Return all character name mappings for a series as {original: translated}."""
        with self._cursor() as cur:
            cur.execute(
                "SELECT original, translated FROM character_names WHERE series_id = ?",
                (series_id,),
            )
            return {row["original"]: row["translated"] for row in cur.fetchall()}

    def lookup_character_name(self, original: str, series_id: str) -> str | None:
        """Look up a single character name translation. Returns None if not found."""
        with self._cursor() as cur:
            cur.execute(
                "SELECT translated FROM character_names WHERE original = ? AND series_id = ?",
                (original, series_id),
            )
            row = cur.fetchone()
            return row["translated"] if row else None

    def delete_character_name(self, original: str, series_id: str) -> bool:
        """Delete a character name mapping."""
        with self._cursor() as cur:
            cur.execute(
                "DELETE FROM character_names WHERE original = ? AND series_id = ?",
                (original, series_id),
            )
            return cur.rowcount > 0


class TranslationMemory:
    """Translation memory with fuzzy matching and context awareness."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self._lock = threading.Lock()
        self._ensure_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=5.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        return conn

    @contextmanager
    def _cursor(self) -> Iterator[sqlite3.Cursor]:
        with self._lock:
            conn = self._connect()
            try:
                yield conn.cursor()
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    def _ensure_schema(self) -> None:
        with self._cursor() as cur:
            cur.executescript(_CREATE_TABLES)

    def store(
        self,
        source: str,
        target: str,
        *,
        source_lang: str = "ja",
        target_lang: str = "en",
        context: str = "",
        series_id: str = "",
        chapter_id: str = "",
        text_type: str = "",
        quality: float = 1.0,
        engine: str = "",
    ) -> int:
        """Store a translation pair in memory."""
        h = _source_hash(source)
        with self._cursor() as cur:
            cur.execute(
                """
                INSERT INTO translation_memory
                    (source_hash, source, target, source_lang, target_lang,
                     context, series_id, chapter_id, text_type, quality, engine)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    h,
                    source,
                    target,
                    source_lang,
                    target_lang,
                    context,
                    series_id,
                    chapter_id,
                    text_type,
                    quality,
                    engine,
                ),
            )
            return cur.lastrowid or 0

    def lookup_exact(
        self,
        source: str,
        *,
        source_lang: str = "ja",
        target_lang: str = "en",
        series_id: str = "",
    ) -> list[dict[str, Any]]:
        """Find exact matches for a source segment."""
        h = _source_hash(source)
        with self._cursor() as cur:
            if series_id:
                cur.execute(
                    """
                    SELECT * FROM translation_memory
                    WHERE source_hash = ? AND source_lang = ? AND target_lang = ?
                      AND (series_id = ? OR series_id = '')
                    ORDER BY quality DESC, hit_count DESC
                    LIMIT 5
                    """,
                    (h, source_lang, target_lang, series_id),
                )
            else:
                cur.execute(
                    """
                    SELECT * FROM translation_memory
                    WHERE source_hash = ? AND source_lang = ? AND target_lang = ?
                    ORDER BY quality DESC, hit_count DESC
                    LIMIT 5
                    """,
                    (h, source_lang, target_lang),
                )
            results = [dict(row) for row in cur.fetchall()]

            # Increment hit count for matches
            if results:
                ids = [r["id"] for r in results]
                placeholders = ",".join("?" * len(ids))
                cur.execute(
                    f"UPDATE translation_memory SET hit_count = hit_count + 1 WHERE id IN ({placeholders})",
                    ids,
                )

            return results

    def lookup_fuzzy(
        self,
        source: str,
        *,
        source_lang: str = "ja",
        target_lang: str = "en",
        threshold: float = 0.7,
        limit: int = 5,
    ) -> list[dict[str, Any]]:
        """Fuzzy match against stored translations.

        P0: Simple substring/prefix matching. Full fuzzy search in P1.
        """
        normalized = source.strip().lower()
        with self._cursor() as cur:
            cur.execute(
                """
                SELECT * FROM translation_memory
                WHERE source_lang = ? AND target_lang = ?
                ORDER BY hit_count DESC
                LIMIT 100
                """,
                (source_lang, target_lang),
            )
            candidates = [dict(row) for row in cur.fetchall()]

        # Simple similarity scoring
        scored: list[tuple[float, dict[str, Any]]] = []
        for candidate in candidates:
            cand_src = candidate["source"].strip().lower()
            if not cand_src:
                continue

            # Exact match
            if cand_src == normalized:
                scored.append((1.0, candidate))
                continue

            # Prefix match
            if normalized.startswith(cand_src) or cand_src.startswith(normalized):
                overlap = min(len(normalized), len(cand_src))
                score = overlap / max(len(normalized), len(cand_src))
                if score >= threshold:
                    scored.append((score, candidate))
                continue

            # Substring match
            if cand_src in normalized or normalized in cand_src:
                score = min(len(normalized), len(cand_src)) / max(len(normalized), len(cand_src))
                if score >= threshold:
                    scored.append((score * 0.9, candidate))

        scored.sort(key=lambda x: x[0], reverse=True)
        return [item[1] for item in scored[:limit]]

    def get_stats(self) -> dict[str, Any]:
        """Get translation memory statistics."""
        with self._cursor() as cur:
            cur.execute("SELECT COUNT(*) as total FROM translation_memory")
            total = cur.fetchone()["total"]
            cur.execute(
                "SELECT COUNT(DISTINCT series_id) as series FROM translation_memory WHERE series_id != ''"
            )
            series = cur.fetchone()["series"]
            cur.execute("SELECT AVG(hit_count) as avg_hits FROM translation_memory")
            avg_hits = cur.fetchone()["avg_hits"] or 0.0
            return {
                "total_entries": total,
                "series_count": series,
                "avg_hit_count": round(avg_hits, 2),
            }

    def clear(self, *, series_id: str = "") -> int:
        """Clear translation memory entries."""
        with self._cursor() as cur:
            if series_id:
                cur.execute("DELETE FROM translation_memory WHERE series_id = ?", (series_id,))
            else:
                cur.execute("DELETE FROM translation_memory")
            return cur.rowcount
