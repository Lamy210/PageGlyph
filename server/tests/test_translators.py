from __future__ import annotations

from pageglyph.core.types import TranslationRequest
from pageglyph.translate.openai_compat import OpenAICompatibleTranslator


class StubOpenAI(OpenAICompatibleTranslator):
    def __init__(self) -> None:
        super().__init__(base_url="http://127.0.0.1:1234/v1", model="stub")

    def _chat(self, prompt, *, want_json: bool = False):  # type: ignore[override]
        return "hello", {"segments": 1}


def test_single_strategy_uses_text_not_tuple():
    translator = StubOpenAI()
    translator.strategy = "single"
    result = translator.translate(
        TranslationRequest(texts=["こんにちは"], source_lang="ja", target_lang="en")
    )
    assert result.texts == ["hello"]


def test_reasoning_model_falls_back_to_single_segments():
    translator = StubOpenAI()
    translator.strategy = "batched-json"
    # Valid JSON batch succeeds first; force the batch parser to fail instead.
    original = translator._chat

    def bad_batch(prompt, *, want_json=False):
        if "Segments:" in prompt.user:
            return "not json at all", {}
        return original(prompt, want_json=want_json)

    translator._chat = bad_batch  # type: ignore[method-assign]
    result = translator.translate(
        TranslationRequest(texts=["a", "b"], source_lang="ja", target_lang="en")
    )
    assert result.texts == ["hello", "hello"]


def test_imagetrans_apis_rejects_metadata_host_on_public_server():
    import json

    from pageglyph.config import TranslateSettings
    from pageglyph.translate import translator_from_imagetrans_apis

    apis = json.dumps({"chatGPT": {"host": "http://100.100.100.200", "model": "x"}})

    assert (
        translator_from_imagetrans_apis(
            apis, TranslateSettings(provider="openai"), allow_private=False
        )
        is None
    )


def test_imagetrans_apis_allows_local_host_for_loopback_install():
    import json

    from pageglyph.config import TranslateSettings
    from pageglyph.translate import translator_from_imagetrans_apis

    apis = json.dumps({"chatGPT": {"host": "http://127.0.0.1:1234/v1", "model": "x"}})

    translator = translator_from_imagetrans_apis(
        apis, TranslateSettings(provider="openai"), allow_private=True
    )
    assert translator is not None


def test_segment_id_batch_prompt_includes_ids():
    translator = StubOpenAI()
    prompt = translator.batch_prompt(
        TranslationRequest(
            texts=["a", "b"],
            source_lang="en",
            target_lang="ja",
            segment_ids=["s0", "s1"],
        )
    )
    assert '"id": "s0"' in prompt.user
    assert '"id": "s1"' in prompt.user


def test_segment_id_batch_response_is_validated():
    translator = StubOpenAI()
    translator.strategy = "batched-json"
    original = translator._chat

    def chat(prompt, *, want_json=False):
        if "Segments:" in prompt.user or '"id"' in prompt.user:
            return '[{"id":"s1","text":"two"},{"id":"s0","text":"one"}]', {}
        return original(prompt, want_json=want_json)

    translator._chat = chat  # type: ignore[method-assign]
    result = translator.translate(
        TranslationRequest(
            texts=["a", "b"],
            source_lang="en",
            target_lang="ja",
            segment_ids=["s0", "s1"],
        )
    )
    # The mismatched batch is rejected and retried per segment (positional).
    assert result.texts == ["hello", "hello"]


def test_cache_identity_tracks_endpoint_and_extra_body():
    first = StubOpenAI()
    second = OpenAICompatibleTranslator(
        base_url="http://127.0.0.1:9999/v1", model="stub", extra_body={"x": 1}
    )

    assert first.cache_identity != second.cache_identity
    assert "127.0.0.1" in second.cache_identity


def test_hymt_profile_is_detected():
    translator = OpenAICompatibleTranslator(
        base_url="http://127.0.0.1:11434/v1",
        model="hf.co/tencent/Hy-MT3-1.8B-GGUF:Q4_K_M",
    )
    assert translator.prompt_profile == "hymt"
    assert (
        translator.batch_prompt(
            TranslationRequest(texts=["a"], source_lang="ja", target_lang="en")
        ).system
        == ""
    )
