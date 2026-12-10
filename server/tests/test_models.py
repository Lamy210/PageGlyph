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

    def fake_download(model_spec, destination):
        import struct

        destination.mkdir(parents=True)
        (destination / "config.json").write_text('{"model_type":"test"}', encoding="utf-8")
        header = b'{"__metadata__":{"format":"pt"}}'
        (destination / "model.safetensors").write_bytes(struct.pack("<Q", len(header)) + header)
        (destination / "tokenizer.json").write_text("{}", encoding="utf-8")

    monkeypatch.setattr(models, "_download_mlx_repo", fake_download)

    location = models.install(spec, settings, backend="mlx")

    assert location == str(target)
    assert (target / "config.json").is_file()
    assert not (target / "partial.bin").exists()


def test_mlx_install_rejects_incomplete_download(settings, monkeypatch):
    spec = models.find("qwen3-1.7b")
    target = settings.home / "models" / "qwen3_1_7b-4bit"

    def fake_download(model_spec, destination):
        destination.mkdir(parents=True)
        (destination / "config.json").write_text('{"model_type":"test"}', encoding="utf-8")

    monkeypatch.setattr(models, "_download_mlx_repo", fake_download)

    try:
        models.install(spec, settings, backend="mlx")
    except RuntimeError as exc:
        assert "complete" in str(exc)
    else:
        raise AssertionError("expected RuntimeError")
    assert not target.exists()


def test_mlx_install_rejects_gated_model(settings):
    spec = models.find("translategemma-4b")

    try:
        models.install(spec, settings, backend="mlx")
    except ValueError as exc:
        assert "gated" in str(exc)
    else:
        raise AssertionError("expected gated model to be refused")


def test_recommendation_skips_webllm_and_partial_dirs(settings, monkeypatch):
    models_dir = settings.home / "models"
    webllm = models_dir / "webllm"
    webllm.mkdir(parents=True)
    (webllm / "webllm.js").write_text("bundle", encoding="utf-8")
    partial = models_dir / "qwen3_4b-4bit"
    partial.mkdir()
    (partial / "config.json").write_text("{}", encoding="utf-8")

    monkeypatch.setattr(models, "installed_ollama_models", lambda host=None: [])

    assert models.installed_mlx_models(settings) == []
    assert models.recommendation(settings) == ""


def test_mlx_completeness_rejects_empty_weights(settings):
    target = settings.home / "models" / "qwen3_4b-4bit"
    target.mkdir(parents=True)
    (target / "config.json").write_text('{"model_type":"test"}', encoding="utf-8")
    (target / "model.safetensors").write_bytes(b"")
    (target / "tokenizer.json").write_text("{}", encoding="utf-8")

    assert models._is_complete_mlx(target) is False


def test_recommendation_skips_manually_installed_gated_dir(settings, monkeypatch):
    import struct

    gated = settings.home / "models" / "translategemma_4b-4bit"
    gated.mkdir(parents=True)
    (gated / "config.json").write_text('{"model_type":"test"}', encoding="utf-8")
    header = b'{"__metadata__":{"format":"pt"}}'
    (gated / "model.safetensors").write_bytes(struct.pack("<Q", len(header)) + header)
    (gated / "tokenizer.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(models, "installed_ollama_models", lambda host=None: [])

    assert models.recommendation(settings) == ""


def test_ollama_install_verifies_digest(settings, monkeypatch):
    spec = models.find("hymt3-1.8b")

    monkeypatch.setattr(models.shutil, "which", lambda name: "/usr/bin/ollama")
    monkeypatch.setattr(models.subprocess, "run", lambda *a, **k: None)
    monkeypatch.setattr(
        models,
        "installed_ollama_digests",
        lambda host=None: {spec.ollama_tag: spec.sha256.upper()},
    )

    assert models.install(spec, settings, backend="ollama") == spec.ollama_tag


def test_ollama_install_rejects_digest_mismatch(settings, monkeypatch):
    spec = models.find("hymt3-1.8b")

    monkeypatch.setattr(models.shutil, "which", lambda name: "/usr/bin/ollama")
    monkeypatch.setattr(models.subprocess, "run", lambda *a, **k: None)
    monkeypatch.setattr(
        models,
        "installed_ollama_digests",
        lambda host=None: {spec.ollama_tag: "0" * 64},
    )

    try:
        models.install(spec, settings, backend="ollama")
    except RuntimeError as exc:
        assert "digest mismatch" in str(exc)
    else:
        raise AssertionError("expected digest mismatch")


def test_catalog_pins_ollama_digests():
    for alias in ("hymt3-1.8b", "gemma4-12b", "gemma4-e4b"):
        spec = models.find(alias)
        assert len(spec.sha256) == 64
        int(spec.sha256, 16)
