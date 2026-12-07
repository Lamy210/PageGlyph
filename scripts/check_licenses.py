#!/usr/bin/env python3
"""Fail if a linked runtime dependency uses a disallowed licence.

This is a guard rail, not legal advice. Model weights are handled separately in
docs/research/2026-12-ocr-mt-licensing.md.
"""

from __future__ import annotations

import re
import sys
from importlib import metadata

ALLOWED = re.compile(
    r"(apache|mit$|mit license|bsd|isc|mozilla public license|mpl-2|python software foundation|"
    r"psf|historical permission|unlicense|zlib|ofl|sil open font)",
    re.IGNORECASE,
)
DENIED = re.compile(
    r"(agpl|gpl|sspl|cc-by-nc|noncommercial|non-commercial|proprietary)", re.IGNORECASE
)

# Packages that are build/dev only or optional external CLIs, not linked into
# the distributed server. Keep this list short and justified.
IGNORED = {
    "pytest",
    "pytest-asyncio",
    "pytest-cov",
    "ruff",
    "mypy",
    "types-pillow",
    "coverage",
    "pip",
    "setuptools",
    "wheel",
}


def classify(dist: metadata.Distribution) -> str:
    meta = dist.metadata
    text = " ".join(
        [
            meta.get("License") or "",
            meta.get("License-Expression") or "",
            " ".join(meta.get_all("Classifier") or []),
        ]
    )
    if DENIED.search(text):
        return "denied"
    if ALLOWED.search(text):
        return "allowed"
    return "unknown"


def main() -> int:
    failures: list[tuple[str, str, str]] = []
    unknown: list[tuple[str, str]] = []
    seen: set[str] = set()
    for dist in metadata.distributions():
        name = (dist.metadata.get("Name") or "").strip()
        version = dist.version
        if not name or name.lower() in IGNORED or name.lower() in seen:
            continue
        seen.add(name.lower())
        status = classify(dist)
        if status == "denied":
            failures.append((name, version, dist.metadata.get("License") or ""))
        elif status == "unknown":
            unknown.append((name, version))
    if failures:
        print("Disallowed runtime dependency licences:", file=sys.stderr)
        for name, version, license_text in failures:
            print(f"  {name} {version}: {license_text[:120]}", file=sys.stderr)
        return 1
    if unknown:
        print("Dependencies with unrecognised licence metadata (review manually):")
        for name, version in unknown:
            print(f"  {name} {version}")
    print(f"Licence check passed for {len(seen) - len(unknown)} classified packages.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
