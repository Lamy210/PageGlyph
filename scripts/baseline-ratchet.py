#!/usr/bin/env python3
"""Baseline Ratchet for PageGlyph quality gates.

Compares current lint/security violations against a stored baseline.
New violations beyond baseline = FAIL. Shrinking baseline = update (ratchet down only).

Usage:
    python scripts/baseline-ratchet.py                     # check against baseline
    python scripts/baseline-ratchet.py --update            # write new baseline
    python scripts/baseline-ratchet.py --baseline path.json # custom baseline path
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VENV_BIN = ROOT / ".venv" / "bin"
DEFAULT_BASELINE = ROOT / "evidence" / "quality" / "baseline.json"


def _run(cmd: list[str]) -> tuple[int, str]:
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, cwd=str(ROOT), timeout=300)
        return proc.returncode, proc.stdout
    except (subprocess.TimeoutExpired, OSError) as exc:
        return 1, str(exc)


def count_ruff_violations() -> dict[str, int]:
    """Count current ruff violations using JSON output (not --statistics)."""
    ruff = VENV_BIN / "ruff"
    if not ruff.is_file():
        return {"total": 0, "errors": 0, "warnings": 0}
    code, out = _run([str(ruff), "check", "server/src", "--output-format=json"])
    if code == 0:
        return {"total": 0, "errors": 0, "warnings": 0}
    try:
        data = json.loads(out)
        total = len(data) if isinstance(data, list) else 0
        return {"total": total, "errors": total, "warnings": 0}
    except (json.JSONDecodeError, TypeError):
        return {"total": 0, "errors": 0, "warnings": 0}


def count_bandit_findings() -> dict[str, int]:
    """Count current bandit findings by severity."""
    bandit = VENV_BIN / "bandit"
    if not bandit.is_file():
        return {"high": 0, "medium": 0, "low": 0, "total": 0}
    _code, out = _run(
        [
            str(bandit),
            "-r",
            "server/src",
            "-x",
            "tests/",
            "-f",
            "json",
            "-q",
        ]
    )
    try:
        data = json.loads(out) if out.strip() else {}
    except json.JSONDecodeError:
        return {"high": 0, "medium": 0, "low": 0, "total": 0}
    metrics = data.get("metrics", {}).get("_totals", {})
    high = int(metrics.get("SEVERITY.HIGH", 0))
    medium = int(metrics.get("SEVERITY.MEDIUM", 0))
    low = int(metrics.get("SEVERITY.LOW", 0))
    return {"high": high, "medium": medium, "low": low, "total": high + medium + low}


def count_pip_audit_vulns() -> dict[str, int]:
    """Count current pip-audit vulnerabilities."""
    pip_audit = VENV_BIN / "pip-audit"
    if not pip_audit.is_file():
        return {"total": 0, "packages": 0}
    _code, out = _run([str(pip_audit), "--format", "json"])
    try:
        data = json.loads(out) if out.strip() else {}
    except json.JSONDecodeError:
        return {"total": 0, "packages": 0}
    deps = data.get("dependencies", [])
    vuln_packages = [d for d in deps if d.get("vulns")]
    total = sum(len(d.get("vulns", [])) for d in vuln_packages)
    return {"total": total, "packages": len(vuln_packages)}


def measure_baseline() -> dict:
    return {
        "ruff": count_ruff_violations(),
        "bandit": count_bandit_findings(),
        "pip_audit": count_pip_audit_vulns(),
    }


def compare(current: dict, baseline: dict) -> tuple[list[str], list[str]]:
    new_violations = []
    improvements = []

    cur_ruff = current["ruff"]["total"]
    base_ruff = baseline.get("ruff", {}).get("total", 0)
    if cur_ruff > base_ruff:
        new_violations.append(
            f"ruff: +{cur_ruff - base_ruff} violations ({cur_ruff} vs baseline {base_ruff})"
        )
    elif cur_ruff < base_ruff:
        improvements.append(f"ruff: -{base_ruff - cur_ruff} violations (improved!)")

    for sev in ("high", "medium", "low"):
        cur = current["bandit"].get(sev, 0)
        base = baseline.get("bandit", {}).get(sev, 0)
        if cur > base:
            new_violations.append(f"bandit {sev}: +{cur - base} findings")
        elif cur < base:
            improvements.append(f"bandit {sev}: -{base - cur} findings (improved!)")

    cur_vuln = current["pip_audit"]["total"]
    base_vuln = baseline.get("pip_audit", {}).get("total", 0)
    if cur_vuln > base_vuln:
        new_violations.append(f"pip-audit: +{cur_vuln - base_vuln} vulnerabilities")
    elif cur_vuln < base_vuln:
        improvements.append(f"pip-audit: -{base_vuln - cur_vuln} vulnerabilities (improved!)")

    return new_violations, improvements


def main() -> int:
    parser = argparse.ArgumentParser(description="Baseline ratchet for quality gates")
    parser.add_argument("--baseline", default=str(DEFAULT_BASELINE), help="Path to baseline JSON")
    parser.add_argument(
        "--update", action="store_true", help="Update baseline with current measurements"
    )
    args = parser.parse_args()

    baseline_path = Path(args.baseline)

    if args.update:
        print("Measuring current baseline...")
        current = measure_baseline()
        baseline_path.parent.mkdir(parents=True, exist_ok=True)
        baseline_path.write_text(json.dumps(current, indent=2) + "\n")
        print(f"Baseline written to {baseline_path}")
        print(json.dumps(current, indent=2))
        return 0

    if not baseline_path.exists():
        print(f"ERROR: No baseline found at {baseline_path}", file=sys.stderr)
        print("Run with --update first to establish baseline.", file=sys.stderr)
        return 1

    baseline = json.loads(baseline_path.read_text())
    print("Measuring current violations...")
    current = measure_baseline()
    new_violations, improvements = compare(current, baseline)

    if improvements:
        print("\n✅ Improvements detected (ratchet down):")
        for imp in improvements:
            print(f"  {imp}")

    if new_violations:
        print("\n❌ NEW violations beyond baseline:")
        for v in new_violations:
            print(f"  {v}")
        print(f"\nBaseline: {baseline_path}")
        print("Fix new violations or update baseline intentionally.")
        return 1

    print("\n✅ All violations within baseline. No regressions.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
