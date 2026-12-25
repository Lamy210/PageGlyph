from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pytest
from PIL import Image

from pageglyph.archive.jobs import (
    _MAX_EXTRACT_ENTRIES,
    _extract_archive_images,
)


def _make_zip(entries: dict[str, bytes]) -> bytes:
    """Build an in-memory ZIP from a mapping of arcname → raw bytes."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return buf.getvalue()


def _tiny_png() -> bytes:
    img = Image.new("RGB", (8, 8), "white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Happy path
# ---------------------------------------------------------------------------


def test_extract_archive_images_normal(tmp_path: Path) -> None:
    png = _tiny_png()
    data = _make_zip({"page01.png": png, "sub/page02.jpg": png, "readme.txt": b"hi"})
    dest = tmp_path / "out"
    names = _extract_archive_images(data, dest)
    assert sorted(names) == ["page01.png", "sub/page02.jpg"]
    assert (dest / "page01.png").is_file()
    assert (dest / "sub" / "page02.jpg").is_file()
    # Non-image files are skipped.
    assert not (dest / "readme.txt").exists()


def test_extract_skips_macos_metadata(tmp_path: Path) -> None:
    png = _tiny_png()
    data = _make_zip(
        {
            "__MACOSX/._page.png": png,
            "folder/.DS_Store": b"junk",
            "page.png": png,
        }
    )
    names = _extract_archive_images(data, tmp_path / "out")
    assert names == ["page.png"]


# ---------------------------------------------------------------------------
# Path traversal
# ---------------------------------------------------------------------------


def test_extract_rejects_path_traversal(tmp_path: Path) -> None:
    png = _tiny_png()
    data = _make_zip({"../../etc/cron.d/backdoor.png": png})
    with pytest.raises(ValueError, match="path traversal"):
        _extract_archive_images(data, tmp_path / "out")


def test_extract_rejects_absolute_path(tmp_path: Path) -> None:
    png = _tiny_png()
    # zipfile allows absolute names; we must reject them.
    data = _make_zip({"/tmp/evil.png": png})
    with pytest.raises(ValueError, match="path traversal"):
        _extract_archive_images(data, tmp_path / "out")


# ---------------------------------------------------------------------------
# Decompression bomb / entry limits
# ---------------------------------------------------------------------------


def test_extract_rejects_too_many_entries(tmp_path: Path) -> None:
    # Build a ZIP with more entries than the allowed maximum.
    # Use empty files to keep the payload small.
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for i in range(_MAX_EXTRACT_ENTRIES + 1):
            zf.writestr(f"img{i:05d}.png", b"")
    with pytest.raises(ValueError, match="too many entries"):
        _extract_archive_images(buf.getvalue(), tmp_path / "out")


def test_extract_rejects_uncompressed_size_over_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Lower the cap to 0 MB so any non-empty entry triggers the guard,
    # avoiding the need to allocate hundreds of megabytes in a test.
    import pageglyph.archive.jobs as jobs_mod

    monkeypatch.setattr(jobs_mod, "_MAX_EXTRACT_MB", 0)
    data = _make_zip({"huge.png": b"x" * 1024})
    with pytest.raises(ValueError, match="uncompressed size exceeds limit"):
        _extract_archive_images(data, tmp_path / "out")


# ---------------------------------------------------------------------------
# Corrupt archive
# ---------------------------------------------------------------------------


def test_extract_rejects_corrupt_zip(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="invalid or corrupt archive"):
        _extract_archive_images(b"not a zip at all", tmp_path / "out")
