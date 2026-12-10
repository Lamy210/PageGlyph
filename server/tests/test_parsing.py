from __future__ import annotations

import pytest

from pageglyph.core.types import Rect, TextLine
from pageglyph.translate.base import parse_json_translations
from pageglyph.translate.openai_compat import OpenAICompatibleTranslator, chat_endpoint


def test_parse_plain_array():
    assert parse_json_translations('["a","b"]', 2) == ["a", "b"]


def test_parse_fenced_array():
    assert parse_json_translations('```json\n["a","b"]\n```', 2) == ["a", "b"]


def test_parse_object_extra_segments_raise():
    with pytest.raises(ValueError):
        parse_json_translations('{"translations":["a","b","c"]}', 2)


def test_parse_rejects_empty_translation():
    with pytest.raises(ValueError):
        parse_json_translations('["a",""]', 2)


def test_parse_segment_ids_ok():
    content = '[{"id":"s0","text":"one"},{"id":"s1","text":"two"}]'
    assert parse_json_translations(content, 2, expected_ids=["s0", "s1"]) == ["one", "two"]


def test_parse_segment_ids_reorder_rejected():
    content = '[{"id":"s1","text":"two"},{"id":"s0","text":"one"}]'
    with pytest.raises(ValueError, match="segment ids mismatch"):
        parse_json_translations(content, 2, expected_ids=["s0", "s1"])


def test_parse_segment_ids_duplicate_rejected():
    content = '[{"id":"s0","text":"one"},{"id":"s0","text":"uno"}]'
    with pytest.raises(ValueError, match="duplicate"):
        parse_json_translations(content, 2, expected_ids=["s0", "s1"])


def test_parse_segment_ids_unknown_rejected():
    content = '[{"id":"s0","text":"one"},{"id":"x9","text":"two"}]'
    with pytest.raises(ValueError, match="segment ids mismatch"):
        parse_json_translations(content, 2, expected_ids=["s0", "s1"])


def test_parse_segment_ids_missing_rejected():
    content = '[{"id":"s0","text":"one"}]'
    with pytest.raises(ValueError):
        parse_json_translations(content, 2, expected_ids=["s0", "s1"])


def test_parse_segment_ids_empty_text_rejected():
    content = '[{"id":"s0","text":"one"},{"id":"s1","text":""}]'
    with pytest.raises(ValueError):
        parse_json_translations(content, 2, expected_ids=["s0", "s1"])


def test_parse_numbered_lines():
    assert parse_json_translations("1. hello\n2. world", 2) == ["hello", "world"]


def test_parse_wrong_count_raises():
    with pytest.raises(ValueError):
        parse_json_translations('["a"]', 3)


def test_chat_endpoint_variants():
    assert chat_endpoint("http://localhost:11434") == "http://localhost:11434/v1/chat/completions"
    assert (
        chat_endpoint("http://localhost:11434/v1") == "http://localhost:11434/v1/chat/completions"
    )
    assert (
        chat_endpoint("http://localhost:11434/v1/chat/completions")
        == "http://localhost:11434/v1/chat/completions"
    )
    assert (
        chat_endpoint("https://generativelanguage.googleapis.com/v1beta/openai")
        == "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
    )


def test_external_host_requires_opt_in():
    from pageglyph.translate.base import TranslationError

    with pytest.raises(TranslationError):
        OpenAICompatibleTranslator(
            base_url="https://api.openai.com",
            model="gpt",
            api_key="secret",
            allow_external=False,
        )


def test_text_line_imagetrans_shape():
    line = TextLine(text="源", rect=Rect(1, 2, 3, 4), target="source")
    payload = line.to_imagetrans()
    assert payload["text"] == "源"
    assert payload["target"] == "source"
    assert payload["geometry"] == {"X": 1, "Y": 2, "width": 3, "height": 4}
