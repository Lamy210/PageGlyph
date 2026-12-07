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
