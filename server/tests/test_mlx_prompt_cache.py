"""Tests for MLX prompt cache / KV reuse mechanism.

These tests verify the cache management logic without requiring a real MLX
model. Integration tests that exercise actual KV reuse with mlx_lm.generate
are gated behind PAGEGLYPH_TEST_MLX_MODEL.
"""

from __future__ import annotations

import hashlib
from collections import OrderedDict
from unittest.mock import MagicMock, patch

import pytest

from pageglyph.translate.mlx import _MAX_PROMPT_CACHES, MLXTranslator


@pytest.fixture
def translator():
    """Create an MLXTranslator without loading a real model."""
    t = MLXTranslator.__new__(MLXTranslator)
    t._prompt_caches = OrderedDict()
    t._lock = MagicMock()
    t._lock.__enter__ = MagicMock(return_value=None)
    t._lock.__exit__ = MagicMock(return_value=False)
    t._loaded = True
    t._model = MagicMock()
    t._tokenizer = MagicMock()
    t.temperature = 0.1
    t.max_tokens = 2048
    t.model = "test-model"
    return t


class TestPromptCacheManagement:
    """Unit tests for _get_prompt_cache LRU behaviour."""

    def test_same_system_returns_same_cache(self, translator):
        c1 = translator._get_prompt_cache("system-A")
        c2 = translator._get_prompt_cache("system-A")
        assert c1 is c2

    def test_different_systems_return_different_caches(self, translator):
        c1 = translator._get_prompt_cache("system-A")
        c2 = translator._get_prompt_cache("system-B")
        assert c1 is not c2

    def test_lru_eviction_at_capacity(self, translator):
        caches = []
        for i in range(_MAX_PROMPT_CACHES + 3):
            caches.append(translator._get_prompt_cache(f"system-{i}"))
        assert len(translator._prompt_caches) == _MAX_PROMPT_CACHES
        # Earliest entries should have been evicted
        earliest_key = hashlib.sha256(b"system-0").hexdigest()[:16]
        assert earliest_key not in translator._prompt_caches

    def test_access_refreshes_lru_order(self, translator):
        # Fill to capacity
        for i in range(_MAX_PROMPT_CACHES):
            translator._get_prompt_cache(f"system-{i}")
        # Re-access the oldest entry
        translator._get_prompt_cache("system-0")
        # Now add one more — should evict system-1, not system-0
        translator._get_prompt_cache("system-NEW")
        key_0 = hashlib.sha256(b"system-0").hexdigest()[:16]
        key_1 = hashlib.sha256(b"system-1").hexdigest()[:16]
        assert key_0 in translator._prompt_caches
        assert key_1 not in translator._prompt_caches

    def test_cache_is_mutable_list(self, translator):
        cache = translator._get_prompt_cache("sys")
        assert isinstance(cache, list)
        assert len(cache) == 0
        # Simulate mlx_lm.populate
        cache.extend(["tokens", "kv_state"])
        # Same reference on re-access
        assert translator._get_prompt_cache("sys") is cache
        assert len(cache) == 2


class TestGenerateUsesPromptCache:
    """Verify _generate passes prompt_cache to mlx_lm.generate."""

    @pytest.fixture(autouse=True)
    def _mock_available(self):
        with patch.object(
            MLXTranslator, "available", new_callable=lambda: property(lambda self: True)
        ):
            yield

    def test_generate_passes_prompt_cache(self, translator):
        mock_generate = MagicMock(return_value="translated text")
        translator._tokenizer.apply_chat_template.return_value = "<prompt>"

        import sys

        fake_mlx_lm = MagicMock()
        fake_mlx_lm.generate = mock_generate
        sys.modules["mlx_lm"] = fake_mlx_lm
        try:
            translator._generate("system prompt", "user message")
        finally:
            del sys.modules["mlx_lm"]

        mock_generate.assert_called_once()
        call_kwargs = mock_generate.call_args
        assert (
            "prompt_cache" in call_kwargs.kwargs
            or (len(call_kwargs.args) > 0 and isinstance(call_kwargs.args[-1], list))
            or call_kwargs.kwargs.get("prompt_cache") is not None
        )

    def test_consecutive_same_system_reuses_cache_object(self, translator):
        mock_generate = MagicMock(return_value="ok")
        translator._tokenizer.apply_chat_template.return_value = "<p>"

        import sys

        fake_mlx_lm = MagicMock()
        fake_mlx_lm.generate = mock_generate
        sys.modules["mlx_lm"] = fake_mlx_lm
        try:
            translator._generate("same-system", "msg1")
            translator._generate("same-system", "msg2")
        finally:
            del sys.modules["mlx_lm"]

        # Both calls should receive the same cache list object
        cache1 = mock_generate.call_args_list[0].kwargs.get("prompt_cache")
        cache2 = mock_generate.call_args_list[1].kwargs.get("prompt_cache")
        assert cache1 is cache2

    def test_different_systems_use_different_caches(self, translator):
        mock_generate = MagicMock(return_value="ok")
        translator._tokenizer.apply_chat_template.return_value = "<p>"

        import sys

        fake_mlx_lm = MagicMock()
        fake_mlx_lm.generate = mock_generate
        sys.modules["mlx_lm"] = fake_mlx_lm
        try:
            translator._generate("system-A", "msg")
            translator._generate("system-B", "msg")
        finally:
            del sys.modules["mlx_lm"]

        cache_a = mock_generate.call_args_list[0].kwargs.get("prompt_cache")
        cache_b = mock_generate.call_args_list[1].kwargs.get("prompt_cache")
        assert cache_a is not cache_b
