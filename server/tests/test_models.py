from __future__ import annotations

from pageglyph.core import models


def test_catalog_has_apache_default():
    spec = models.find("hymt3-1.8b")
    assert spec.licence == "Apache-2.0"
    assert spec.backend == "ollama"


def test_gemma4_is_in_the_catalogue():
    spec = models.find("gemma4-12b")
    assert spec.licence == "Apache-2.0"
    assert spec.ollama_tag == "gemma4:12b"


def test_unknown_model_raises():
    try:
        models.find("nope")
    except KeyError as exc:
        assert "hymt3-1.8b" in str(exc)
    else:
        raise AssertionError("expected KeyError")


def test_gated_model_is_flagged():
    spec = models.find("translategemma-4b")
    assert "gated" in spec.licence.lower() or "terms" in spec.licence.lower()
    assert spec.status == "gated"


def test_registry_reports_profiles():
    entries = {item["alias"]: item for item in models.registry()}
    assert entries["hymt3-1.8b"]["status"] == "approved"
    assert entries["hymt3-1.8b"]["languages"]
    assert entries["translategemma-4b"]["status"] == "gated"


def test_mlx_install_replaces_incomplete_directory(settings, monkeypatch):
    spec = models.find("qwen3-1.7b")
    target = settings.home / "models" / "qwen3_1_7b-4bit"
    target.mkdir(parents=True)
    (target / "partial.bin").write_text("broken", encoding="utf-8")

    def fake_run(command, check):
        assert check is True
        target.mkdir(parents=True, exist_ok=True)
        (target / "config.json").write_text("{}", encoding="utf-8")

    monkeypatch.setattr(models.subprocess, "run", fake_run)

    location = models.install(spec, settings, backend="mlx")

    assert location == str(target)
    assert (target / "config.json").is_file()
    assert not (target / "partial.bin").exists()


def test_mlx_install_rejects_empty_conversion(settings, monkeypatch):
    spec = models.find("qwen3-1.7b")
    target = settings.home / "models" / "qwen3_1_7b-4bit"

    monkeypatch.setattr(models.subprocess, "run", lambda command, check: None)

    try:
        models.install(spec, settings, backend="mlx")
    except RuntimeError as exc:
        assert "config" in str(exc)
    else:
        raise AssertionError("expected RuntimeError")
    assert not target.exists()
