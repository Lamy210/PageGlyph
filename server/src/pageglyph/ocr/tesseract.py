"""Tesseract 5 CLI backend (optional, GPL-compatible via process boundary)."""

from __future__ import annotations

import csv
import io
import logging
import shutil
import subprocess
import tempfile
from collections import defaultdict
from pathlib import Path

from PIL import Image

from pageglyph.core.types import OcrResult, Rect, TextLine

from .base import OcrEngine, estimate_vertical, group_words_into_lines

log = logging.getLogger(__name__)

_LANG_MAP = {
    "ja": "jpn",
    "en": "eng",
    "zh": "chi_sim",
    "zh-Hant": "chi_tra",
    "ko": "kor",
    "fr": "fra",
    "de": "deu",
    "es": "spa",
    "pt": "por",
    "it": "ita",
    "ru": "rus",
    "ar": "ara",
    "hi": "hin",
    "th": "tha",
    "vi": "vie",
}


class TesseractEngine(OcrEngine):
    name = "tesseract"

    def __init__(self, *, cmd: str = "tesseract", min_score: float = 0.3) -> None:
        self.cmd = cmd
        self.min_score = min_score
        self._cache_identity: str | None = None

    @property
    def cache_identity(self) -> str:
        """Tesseract binary identity; languages are already in the cache key."""
        if self._cache_identity is None:
            binary = shutil.which(self.cmd) or self.cmd
            try:
                stat = Path(binary).stat()
                self._cache_identity = f"tesseract|{binary}|{stat.st_size}|{stat.st_mtime_ns}"
            except OSError:
                self._cache_identity = f"tesseract|{binary}"
        return self._cache_identity

    @property
    def available(self) -> bool:
        return shutil.which(self.cmd) is not None

    def _recognize(self, image: Image.Image, languages: list[str]) -> OcrResult:
        if not self.available:
            raise RuntimeError("tesseract is not installed")
        langs = "+".join(_LANG_MAP.get(lang, lang) for lang in languages) or "eng"
        with tempfile.TemporaryDirectory(prefix="pageglyph-ocr-") as tmp:
            src = Path(tmp) / "input.png"
            image.save(src)
            proc = subprocess.run(
                [self.cmd, str(src), "stdout", "-l", langs, "--psm", "3", "tsv"],
                capture_output=True,
                text=True,
                timeout=120,
                check=False,
            )
        if proc.returncode != 0:
            raise RuntimeError(f"tesseract failed: {proc.stderr.strip()[:300]}")
        rows = list(csv.DictReader(io.StringIO(proc.stdout), delimiter="\t"))
        grouped: dict[tuple[str, str, str], list[TextLine]] = defaultdict(list)
        for row in rows:
            text = (row.get("text") or "").strip()
            if not text:
                continue
            try:
                conf = float(row.get("conf") or -1)
            except ValueError:
                continue
            if conf < self.min_score * 100:
                continue
            key = (row.get("block_num", "0"), row.get("par_num", "0"), row.get("line_num", "0"))
            rect = Rect(
                int(row["left"]),
                int(row["top"]),
                max(1, int(row["width"])),
                max(1, int(row["height"])),
            )
            grouped[key].append(
                TextLine(text=text, rect=rect, score=conf / 100, direction="horizontal")
            )
        lines: list[TextLine] = []
        for words in grouped.values():
            merged = group_words_into_lines(words)
            for line in merged:
                line.direction = (
                    "vertical" if estimate_vertical(line.text, line.rect) else "horizontal"
                )
                lines.append(line)
        return OcrResult(lines=lines, engine=self.name)
