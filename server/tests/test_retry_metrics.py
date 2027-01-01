"""Tests for retry/backoff metrics and circuit breaker in OpenAI-compatible translator."""

from __future__ import annotations

import sys
from pathlib import Path

# Ensure correct worktree src is on path
_src = str(Path(__file__).resolve().parent.parent / "src")
if _src not in sys.path:
    sys.path.insert(0, _src)
for _mod in list(sys.modules):
    if _mod.startswith("pageglyph"):
        del sys.modules[_mod]

import pytest  # noqa: E402

from pageglyph.core.metrics import CircuitBreaker, Metrics  # noqa: E402
from pageglyph.translate.base import TranslationError  # noqa: E402
from pageglyph.translate.openai_compat import OpenAICompatibleTranslator  # noqa: E402


class TestCircuitBreaker:
    """Verify CircuitBreaker state transitions."""

    def test_starts_closed(self) -> None:
        cb = CircuitBreaker(threshold=3)
        assert not cb.is_open
        assert cb.consecutive_failures == 0

    def test_trips_after_threshold_failures(self) -> None:
        cb = CircuitBreaker(threshold=3)
        cb.record_failure()
        cb.record_failure()
        assert not cb.is_open
        cb.record_failure()
        assert cb.is_open
        assert cb.consecutive_failures == 3

    def test_resets_on_success(self) -> None:
        cb = CircuitBreaker(threshold=2)
        cb.record_failure()
        cb.record_failure()
        assert cb.is_open
        cb.record_success()
        assert not cb.is_open
        assert cb.consecutive_failures == 0

    def test_threshold_minimum_is_one(self) -> None:
        cb = CircuitBreaker(threshold=0)
        assert cb.threshold == 1
        cb.record_failure()
        assert cb.is_open


class FakeTranslatorForMetrics(OpenAICompatibleTranslator):
    """Test double that simulates HTTP success/failure without network.

    Overrides both _request (used by batch path) and _chat (used by
    single-segment fallback) to simulate failures consistently.
    """

    name = "fake-metrics"

    def __init__(self, *, metrics: Metrics | None = None, fail_count: int = 0):
        # Skip parent __init__ to avoid HTTP client creation
        self.model = "test-model"
        self.temperature = 0.1
        self.max_tokens = 2048
        self.batch_size = 12
        self.max_input_chars = 10000
        self.strategy = "single"  # Avoid batch→single fallback complexity
        self.json_mode = False
        self.prompt_profile = "generic"
        self.base_url = "http://localhost:11434/v1"
        self.api_key = ""
        self.extra_body = {}
        self._allow_private_fetch = True
        self._client_lock = __import__("threading").Lock()
        self._metrics = metrics
        self._circuit_breaker = CircuitBreaker(threshold=5)
        self._fail_count = fail_count
        self._call_count = 0

    def _simulate_call(self) -> None:
        """Record metrics and possibly raise based on fail_count."""
        self._call_count += 1
        if self._circuit_breaker.is_open:
            raise TranslationError(
                f"{self.name} circuit breaker open after {self._circuit_breaker.consecutive_failures} consecutive failures"
            )
        if self._call_count <= self._fail_count:
            if self._metrics is not None:
                self._metrics.inc("translate_requests_total")
                self._metrics.inc("translate_errors_total")
                self._metrics.observe("translate_http_duration", 0.05)
                self._circuit_breaker.record_failure()
            raise TranslationError(f"{self.name} request failed: simulated error")
        if self._metrics is not None:
            self._metrics.inc("translate_requests_total")
            self._metrics.observe("translate_http_duration", 0.1)
            self._circuit_breaker.record_success()

    def _request(self, messages, *, temperature=None, max_tokens=None, want_json=False):
        self._simulate_call()
        return {
            "choices": [{"message": {"content": '{"translations": [{"id": "s0", "text": "ok"}]}'}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5},
            "model": self.model,
        }

    def _chat(self, prompt, *, want_json=False):
        self._simulate_call()
        # strategy="single" uses _chat return[0].strip() as the translation directly
        return "ok", {"prompt_tokens": 10, "completion_tokens": 5}


class TestRetryMetricsWiring:
    """Verify metrics are recorded on success and failure."""

    def test_success_records_request_and_duration(self) -> None:
        m = Metrics()
        t = FakeTranslatorForMetrics(metrics=m, fail_count=0)
        t.translate_single("test", "ja", "en")
        rendered = m.render()
        assert "pageglyph_translate_requests_total 1" in rendered
        assert "pageglyph_translate_http_duration_seconds_count 1" in rendered
        assert "pageglyph_translate_errors_total" not in rendered

    def test_failure_records_error_counter(self) -> None:
        m = Metrics()
        t = FakeTranslatorForMetrics(metrics=m, fail_count=1)
        with pytest.raises(TranslationError, match="simulated error"):
            t.translate_single("test", "ja", "en")
        rendered = m.render()
        assert "pageglyph_translate_requests_total 1" in rendered
        assert "pageglyph_translate_errors_total 1" in rendered

    def test_circuit_breaker_blocks_after_threshold(self) -> None:
        m = Metrics()
        t = FakeTranslatorForMetrics(metrics=m, fail_count=10)
        # Trip the breaker (threshold=5)
        for _ in range(5):
            with pytest.raises(TranslationError):
                t.translate_single("test", "ja", "en")
        # Next call should be blocked by circuit breaker
        with pytest.raises(TranslationError, match="circuit breaker open"):
            t.translate_single("test", "ja", "en")

    def test_no_metrics_does_not_crash(self) -> None:
        t = FakeTranslatorForMetrics(metrics=None, fail_count=0)
        result = t.translate_single("test", "ja", "en")
        assert result == "ok"

    def test_metrics_none_skips_recording(self) -> None:
        t = FakeTranslatorForMetrics(metrics=None, fail_count=1)
        with pytest.raises(TranslationError):
            t.translate_single("test", "ja", "en")
        # No crash, no metrics recorded
