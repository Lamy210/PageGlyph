from __future__ import annotations

import textwrap

import pytest

from pageglyph.config import load_settings


def test_env_overrides(monkeypatch, tmp_path):
    monkeypatch.setenv("PAGEGLYPH_HOME", str(tmp_path))
    monkeypatch.setenv("PAGEGLYPH_SERVER__PORT", "54321")
    monkeypatch.setenv("PAGEGLYPH_TRANSLATE__MODEL", "qwen3:4b")
    monkeypatch.setenv("PAGEGLYPH_CACHE__ENABLED", "false")
    settings = load_settings()
    assert settings.server.port == 54321
    assert settings.translate.model == "qwen3:4b"
    assert settings.cache.enabled is False


def test_toml_config(monkeypatch, tmp_path):
    monkeypatch.setenv("PAGEGLYPH_HOME", str(tmp_path))
    (tmp_path / "config.toml").write_text(
        textwrap.dedent(
            """
            [server]
            port = 51234

            [translate]
            provider = "none"
            target_lang = "ja"
            """
        )
    )
    settings = load_settings()
    assert settings.server.port == 51234
    assert settings.translate.provider == "none"
    assert settings.translate.target_lang == "ja"


def test_invalid_port(tmp_path, monkeypatch):
    monkeypatch.setenv("PAGEGLYPH_HOME", str(tmp_path))
    monkeypatch.setenv("PAGEGLYPH_SERVER__PORT", "99999")
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        load_settings()


def test_public_requires_token(monkeypatch, tmp_path):
    from pageglyph.app import create_app
    from pageglyph.config import Settings

    monkeypatch.setenv("PAGEGLYPH_HOME", str(tmp_path))
    settings = Settings(home=tmp_path)
    settings.server.public = True
    with pytest.raises(RuntimeError):
        create_app(settings)


def test_redacted_config_cli(monkeypatch, tmp_path, capsys):
    from pageglyph.__main__ import main

    monkeypatch.setenv("PAGEGLYPH_HOME", str(tmp_path))
    monkeypatch.setenv("PAGEGLYPH_SERVER__API_TOKEN", "top-secret")
    assert main(["config"]) == 0
    output = capsys.readouterr().out
    assert "top-secret" not in output
    assert "***" in output


def test_cache_path(tmp_path, monkeypatch):
    monkeypatch.setenv("PAGEGLYPH_HOME", str(tmp_path))
    settings = load_settings()
    assert settings.cache_path().parent == tmp_path / "cache"
