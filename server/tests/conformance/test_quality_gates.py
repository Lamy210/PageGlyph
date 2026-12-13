"""Quality Gate Conformance Tests (Phase 6.3–6.4).

Synthetic violation files verify each gate detects what it should.
These tests CREATE temporary files with intentional violations,
run the relevant tool, assert detection, and clean up after themselves.

Run explicitly (outside normal pytest testpaths):
    .venv/bin/python -m pytest server/tests/conformance/ -v
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
VENV_BIN = ROOT / ".venv" / "bin"


def _tool_path(name: str) -> Path | None:
    p = VENV_BIN / name
    return p if p.is_file() else None


@pytest.fixture()
def tmp_py(tmp_path):
    """Create a temporary Python file; cleaned up by tmp_path fixture."""
    f = tmp_path / "synthetic_violation.py"
    yield f


class TestRuffDetection:
    def test_detects_unused_import(self, tmp_py):
        ruff = _tool_path("ruff")
        if ruff is None:
            pytest.skip("ruff not installed in venv")
        tmp_py.write_text("import os\nimport sys\nprint('hello')\n")
        result = subprocess.run(
            [str(ruff), "check", str(tmp_py)],
            capture_output=True,
            text=True,
        )
        assert result.returncode != 0, "ruff should detect unused imports"
        assert "F401" in result.stdout, f"Expected F401 in output: {result.stdout}"

    def test_detects_formatting_violation(self, tmp_py):
        ruff = _tool_path("ruff")
        if ruff is None:
            pytest.skip("ruff not installed in venv")
        tmp_py.write_text("x=1+2\ny  =   3\n")
        result = subprocess.run(
            [str(ruff), "format", "--check", str(tmp_py)],
            capture_output=True,
            text=True,
        )
        assert result.returncode != 0, "ruff format should detect formatting issues"

    def test_passes_clean_file(self, tmp_py):
        ruff = _tool_path("ruff")
        if ruff is None:
            pytest.skip("ruff not installed in venv")
        tmp_py.write_text('"""Clean module."""\n\nx = 1 + 2\n')
        result = subprocess.run(
            [str(ruff), "check", str(tmp_py)],
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, f"clean file should pass: {result.stdout}"


class TestBanditDetection:
    def test_detects_hardcoded_password(self, tmp_py):
        bandit = _tool_path("bandit")
        if bandit is None:
            pytest.skip("bandit not installed in venv")
        tmp_py.write_text('password = "super_secret_123"\n')
        result = subprocess.run(
            [str(bandit), str(tmp_py), "-f", "json", "-q"],
            capture_output=True,
            text=True,
        )
        # Bandit exits 1 when findings exist
        assert result.returncode == 1, f"bandit should fail on hardcoded password: {result.stdout}"
        data = json.loads(result.stdout)
        findings = data.get("results", [])
        assert len(findings) > 0, "bandit should report at least one finding"
        assert any("B105" in r.get("test_id", "") for r in findings), (
            f"Expected B105 finding: {[r.get('test_id') for r in findings]}"
        )

    def test_detects_sql_injection(self, tmp_py):
        bandit = _tool_path("bandit")
        if bandit is None:
            pytest.skip("bandit not installed in venv")
        # B608 requires string formatting, not concatenation
        tmp_py.write_text('query = f"SELECT * FROM users WHERE id = {user_input}"\n')
        result = subprocess.run(
            [str(bandit), str(tmp_py), "-f", "json", "-q"],
            capture_output=True,
            text=True,
        )
        assert result.returncode == 1, f"bandit should fail on SQL injection: {result.stdout}"
        data = json.loads(result.stdout)
        findings = data.get("results", [])
        assert any("B608" in r.get("test_id", "") for r in findings), (
            f"Expected B608 finding: {[r.get('test_id') for r in findings]}"
        )


class TestGitleaksDetection:
    def test_detects_generic_secret(self, tmp_path):
        import shutil

        if not shutil.which("gitleaks"):
            pytest.skip("gitleaks not installed")
        # Use a high-entropy secret pattern that gitleaks reliably detects
        secret_file = tmp_path / "secrets.py"
        # Use a high-entropy synthetic secret that gitleaks detects via
        # generic-api-key rule but is NOT a real provider token (avoids
        # GitHub Push Protection blocking the commit).
        secret_file.write_text(
            'API_SECRET = "ghp_SYNTHETICtestTOKENforCONFORMANCEonly1234567890"\n'
        )
        result = subprocess.run(
            ["gitleaks", "detect", "--source", str(tmp_path), "--no-git", "--no-banner"],
            capture_output=True,
            text=True,
        )
        # gitleaks exits 1 when findings exist, 0 when clean
        assert result.returncode == 1, (
            f"gitleaks should detect secret: {result.stdout}{result.stderr}"
        )

    def test_passes_clean_directory(self, tmp_path):
        import shutil

        if not shutil.which("gitleaks"):
            pytest.skip("gitleaks not installed")
        clean_file = tmp_path / "safe.txt"
        clean_file.write_text("This is just normal text with no secrets.\n")
        result = subprocess.run(
            ["gitleaks", "detect", "--source", str(tmp_path), "--no-git", "--no-banner"],
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, f"clean dir should pass: {result.stdout}{result.stderr}"


class TestEvidenceSchema:
    def test_schema_file_exists(self):
        schema = ROOT / "evidence" / "quality" / "schema.json"
        assert schema.exists(), "evidence/quality/schema.json must exist"

    def test_schema_is_valid_json(self):
        schema = ROOT / "evidence" / "quality" / "schema.json"
        data = json.loads(schema.read_text())
        assert "$schema" in data
        assert "properties" in data
        for key in ("commit_sha", "tree_hash", "tools", "results", "overall"):
            assert key in data["properties"], f"schema missing required property: {key}"


class TestBaselineRatchet:
    def test_ratchet_script_exists(self):
        script = ROOT / "scripts" / "baseline-ratchet.py"
        assert script.exists(), "scripts/baseline-ratchet.py must exist"

    def test_ratchet_update_creates_baseline(self, tmp_path):
        baseline = tmp_path / "baseline.json"
        python = _tool_path("python") or "python3"
        result = subprocess.run(
            [
                str(python),
                str(ROOT / "scripts" / "baseline-ratchet.py"),
                "--baseline",
                str(baseline),
                "--update",
            ],
            capture_output=True,
            text=True,
            cwd=str(ROOT),
        )
        assert result.returncode == 0, f"ratchet --update failed: {result.stderr}"
        assert baseline.exists(), "baseline file should be created"
        data = json.loads(baseline.read_text())
        assert "ruff" in data
        assert "bandit" in data
        assert "pip_audit" in data


class TestEvidenceGenerator:
    def test_evidence_script_exists(self):
        script = ROOT / "scripts" / "quality_evidence.py"
        assert script.exists(), "scripts/quality_evidence.py must exist"

    def test_dry_run_produces_valid_json(self):
        python = _tool_path("python") or "python3"
        # Use --only to run fast gates only (avoid full pytest suite timeout)
        result = subprocess.run(
            [
                str(python),
                str(ROOT / "scripts" / "quality_evidence.py"),
                "--dry-run",
                "--only",
                "lint",
                "format",
            ],
            capture_output=True,
            text=True,
            cwd=str(ROOT),
            timeout=60,
        )
        # Extract JSON from output (may have stderr mixed in)
        try:
            record = json.loads(result.stdout)
        except json.JSONDecodeError:
            start = result.stdout.find("{")
            end = result.stdout.rfind("}") + 1
            if start >= 0 and end > start:
                record = json.loads(result.stdout[start:end])
            else:
                pytest.fail(f"evidence --dry-run did not produce valid JSON: {result.stdout[:500]}")
        assert "overall" in record
        assert record["overall"] in ("PASS", "FAIL", "WARN")
        assert "results" in record
        assert "tools" in record
