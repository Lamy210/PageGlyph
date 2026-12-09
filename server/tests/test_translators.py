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
