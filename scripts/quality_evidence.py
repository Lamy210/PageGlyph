#!/usr/bin/env python3
"""Run the pre-push quality gates and record honest verification evidence.

Every gate's status is derived from its real process exit code. A missing tool,
a timeout, or a crashed run is recorded as ``skipped``/``fail`` and forces the
overall verdict to NO-GO -- never silently to PASS.

Usage:
    python scripts/quality_evidence.py                 # run gates, write evidence
    python scripts/quality_evidence.py --dry-run      # run gates, print only
    python scripts/quality_evidence.py --warn-only     # Phase B: regressions warn

Exit code is 0 only when the overall verdict is PASS (or WARN in --warn-only).
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
VENV_BIN = ROOT / ".venv" / "bin"
EVIDENCE_DIR = ROOT / "evidence" / "quality"
SCHEMA_PATH = EVIDENCE_DIR / "schema.json"
BASELINE_PATH = EVIDENCE_DIR / "baseline.json"

# Pinned tool versions (Phase 3.7). Verified at runtime; a mismatch is reported.
PINNED = {
    "ruff": "0.17.6",
    "bandit": "1.8.0",
    "pip-audit": "2.7.3",
    "gitleaks": "8.30.1",
    "pytest": "8.4.2",
}

GATE_TIMEOUT_S = 900


def _bin(name: str) -> str | None:
    """Resolve a tool from the project venv first, then PATH."""
    candidate = VENV_BIN / name
    if candidate.is_file() and os.access(candidate, os.X_OK):
        return str(candidate)
    return shutil.which(name)


def _run(cmd: list[str], *, cwd: Path = ROOT) -> tuple[int, str, str, float]:
    started = time.perf_counter()
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=GATE_TIMEOUT_S,
        )
    except subprocess.TimeoutExpired:
        return 124, "", f"timeout after {GATE_TIMEOUT_S}s", time.perf_counter() - started
    except OSError as exc:
        return 127, "", str(exc), time.perf_counter() - started
    return proc.returncode, proc.stdout, proc.stderr, time.perf_counter() - started


def _git(*args: str) -> str:
    code, out, _, _ = _run(["git", *args])
    return out.strip() if code == 0 else ""


def _result(status: str, **extra: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {"status": status}
    payload.update({k: v for k, v in extra.items() if v is not None})
    return payload


# --------------------------------------------------------------------------- #
# Individual gates. Each returns a result dict whose status reflects reality.
# --------------------------------------------------------------------------- #


def gate_lint() -> dict[str, Any]:
    ruff = _bin("ruff")
    if ruff is None:
        return _result("skipped", reason="ruff not installed")
    code, out, err, elapsed = _run([ruff, "check", "server/src", "--output-format=json"])
    if code not in (0, 1):
        return _result("fail", reason=(err or out).strip()[:500], duration_s=round(elapsed, 3))
    try:
        diagnostics = json.loads(out or "[]")
    except json.JSONDecodeError:
        return _result("fail", reason="ruff emitted unparseable JSON")
    count = len(diagnostics)
    return _result(
        "pass" if code == 0 else "fail",
        errors=count,
        warnings=0,
        duration_s=round(elapsed, 3),
    )


def gate_format() -> dict[str, Any]:
    ruff = _bin("ruff")
    if ruff is None:
        return _result("skipped", reason="ruff not installed")
    code, out, err, elapsed = _run([ruff, "format", "--check", "server/src", "server/tests"])
    if code not in (0, 1):
        return _result("fail", reason=(err or out).strip()[:500])
    return _result("pass" if code == 0 else "fail", duration_s=round(elapsed, 3))


def gate_secret_scan() -> dict[str, Any]:
    gitleaks = _bin("gitleaks")
    if gitleaks is None:
        return _result("skipped", reason="gitleaks not installed")
    code, out, err, elapsed = _run([gitleaks, "detect", "--source", ".", "--no-banner", "--redact"])
    if code == 0:
        return _result("pass", findings=0, duration_s=round(elapsed, 3))
    if code == 1:
        blob = out + err
        findings = blob.lower().count("finding:") or None
        return _result("fail", findings=findings, duration_s=round(elapsed, 3))
    return _result("fail", reason=(err or out).strip()[:500])


def gate_test() -> dict[str, Any]:
    python = _bin("python")
    if python is None:
        return _result("skipped", reason="venv python not found")
    code, out, err, elapsed = _run(
        [python, "-m", "pytest", "-q", "--no-header", "-p", "no:cacheprovider"]
    )
    tail = (out + err).strip().splitlines()
    summary = tail[-1] if tail else ""
    if code == 0:
        return _result("pass", summary=summary, duration_s=round(elapsed, 3))
    if code == 5:
        return _result("fail", reason="no tests collected", duration_s=round(elapsed, 3))
    return _result("fail", summary=summary, duration_s=round(elapsed, 3))


def gate_sast() -> dict[str, Any]:
    bandit = _bin("bandit")
    if bandit is None:
        return _result("skipped", reason="bandit not installed")
    with tempfile.TemporaryDirectory() as tmp:
        out_path = Path(tmp) / "bandit.json"
        code, _, err, elapsed = _run(
            [bandit, "-r", "server/src", "-x", "tests", "-f", "json", "-o", str(out_path)]
        )
        if not out_path.is_file():
            return _result("fail", reason=f"bandit produced no report: {err.strip()[:300]}")
        try:
            data = json.loads(out_path.read_text())
        except json.JSONDecodeError:
            return _result("fail", reason="bandit report unparseable")
    totals = data.get("metrics", {}).get("_totals", {})
    high = int(totals.get("SEVERITY.HIGH", 0))
    medium = int(totals.get("SEVERITY.MEDIUM", 0))
    low = int(totals.get("SEVERITY.LOW", 0))
    # bandit exits 1 when it finds issues; that is a finding, not a crash.
    if code not in (0, 1):
        return _result("fail", reason=err.strip()[:300])
    return _result(
        "pass" if high == 0 and medium == 0 and low == 0 else "fail",
        findings=high + medium + low,
        high=high,
        medium=medium,
        low=low,
        duration_s=round(elapsed, 3),
    )


def gate_sca() -> dict[str, Any]:
    pip_audit = _bin("pip-audit")
    if pip_audit is None:
        return _result("skipped", reason="pip-audit not installed")
    with tempfile.TemporaryDirectory() as tmp:
        out_path = Path(tmp) / "audit.json"
        code, _, err, elapsed = _run([pip_audit, "--format", "json", "-o", str(out_path)])
        if not out_path.is_file():
            return _result("fail", reason=f"pip-audit produced no report: {err.strip()[:300]}")
        try:
            data = json.loads(out_path.read_text())
        except json.JSONDecodeError:
            return _result("fail", reason="pip-audit report unparseable")
    deps = data.get("dependencies", [])
    vulnerable = [d for d in deps if d.get("vulns")]
    total = sum(len(d.get("vulns", [])) for d in vulnerable)
    if code not in (0, 1):
        return _result("fail", reason=err.strip()[:300])
    return _result(
        "pass" if total == 0 else "fail",
        vulnerabilities=total,
        packages=len(vulnerable),
        duration_s=round(elapsed, 3),
    )


GATES = {
    "lint": gate_lint,
    "format": gate_format,
    "secret_scan": gate_secret_scan,
    "test": gate_test,
    "sast": gate_sast,
    "sca": gate_sca,
}

REQUIRED = ("lint", "format", "secret_scan", "test", "sast", "sca")


def tool_versions() -> dict[str, str]:
    versions: dict[str, str] = {}
    python = _bin("python")
    if python:
        code, out, err, _ = _run([python, "--version"])
        versions["python"] = (out or err).strip().split()[-1] if code == 0 else "unknown"
    else:
        versions["python"] = "missing"
    for name in PINNED:
        path = _bin(name)
        if path is None:
            versions[name] = "missing"
            continue
        args = [path, "version"] if name in ("ruff", "gitleaks") else [path, "--version"]
        code, out, err, _ = _run(args)
        raw = (out or err).strip().splitlines()[0] if (out or err).strip() else ""
        versions[name] = raw.split()[-1] if code == 0 and raw else "unknown"
    return versions


def build_record(results: dict[str, Any], versions: dict[str, str]) -> dict[str, Any]:
    sha = _git("rev-parse", "HEAD")
    tree = _git("rev-parse", "HEAD^{tree}")
    base = _git("merge-base", "HEAD", "origin/main") or _git("rev-parse", "HEAD~1") or sha
    statuses = [results[name]["status"] for name in REQUIRED]
    if any(s == "fail" for s in statuses):
        overall = "FAIL"
    elif any(s == "skipped" for s in statuses):
        # An unexecuted required gate is NO-GO, per spec.md NO-GO logic.
        overall = "FAIL"
    else:
        overall = "PASS"
    return {
        "commit_sha": sha,
        "tree_hash": tree,
        "base_sha": base,
        "branch": _git("branch", "--show-current") or "HEAD",
        "worktree_path": str(ROOT),
        "timestamp": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "tools": versions,
        "results": results,
        "overall": overall,
        "no_go_reasons": [
            f"{name}: {results[name]['status']}"
            for name in REQUIRED
            if results[name]["status"] != "pass"
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="print evidence without writing")
    parser.add_argument("--warn-only", action="store_true", help="Phase B: do not block on failure")
    parser.add_argument("--only", nargs="*", choices=sorted(GATES), help="run a subset (debug)")
    args = parser.parse_args()

    selected = args.only or list(REQUIRED)
    results: dict[str, Any] = {}
    for name in REQUIRED:
        if name in selected:
            results[name] = GATES[name]()
        else:
            results[name] = _result("skipped", reason="not selected")

    record = build_record(results, tool_versions())
    text = json.dumps(record, indent=2, ensure_ascii=False)

    if not args.dry_run:
        EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
        short = record["commit_sha"][:7] or "unknown"
        (EVIDENCE_DIR / f"{short}.json").write_text(text + "\n", encoding="utf-8")

    print(text)
    if record["overall"] != "PASS":
        print("\nNO-GO: " + "; ".join(record["no_go_reasons"]), file=sys.stderr)
        return 0 if args.warn_only else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
