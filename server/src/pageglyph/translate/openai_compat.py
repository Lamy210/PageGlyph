"""OpenAI-compatible chat-completions translator.

Works with Ollama, LM Studio, llama.cpp server, vLLM, MLX server and hosted
OpenAI-compatible APIs.  External hosts are only used when the user explicitly
sets ``translate.allow_external`` (or supplies a host via the ImageTrans
``apis`` parameter, which is itself an explicit opt-in).
"""

from __future__ import annotations

import ipaddress
import json
import logging
import threading
import time
from hashlib import sha256
from typing import Any
from urllib.parse import urlparse

import httpx

from pageglyph.core.metrics import CircuitBreaker, Metrics
from pageglyph.core.prompts import is_hymt_model
from pageglyph.core.types import TranslationRequest, TranslationResult

from .base import (
    TranslationError,
    Translator,
    chunk_segments,
    parse_json_translations,
)

log = logging.getLogger(__name__)


def is_local_url(url: str) -> bool:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if host in {"localhost", "127.0.0.1", "::1", "0.0.0.0"}:
        return True
    try:
        return ipaddress.ip_address(host).is_private
    except ValueError:
        return False


def chat_endpoint(base_url: str) -> str:
    base = base_url.strip().rstrip("/")
    if not base:
        raise ValueError("translation base_url is empty")
    if base.endswith("/chat/completions"):
        return base
    if base.endswith("/v1"):
        return base + "/chat/completions"
    # Gemini's OpenAI-compatible surface is /v1beta/openai/chat/completions,
    # not /v1beta/openai/v1/chat/completions.
    if base.endswith("/openai"):
        return base + "/chat/completions"
    return base + "/v1/chat/completions"


class OpenAICompatibleTranslator(Translator):
    name = "openai"
    supports_segment_ids = True

    @property
    def cache_identity(self) -> str:
        parsed = urlparse(self.base_url)
        endpoint = f"{parsed.scheme}://{parsed.hostname or ''}:{parsed.port or ''}"
        extra = sha256(
            json.dumps(self.extra_body, sort_keys=True, ensure_ascii=False, default=str).encode()
        ).hexdigest()[:12]
        key_fp = sha256(self.api_key.encode()).hexdigest()[:8] if self.api_key else ""
        return (
            f"{super().cache_identity}|{endpoint}|temp={self.temperature}"
            f"|max_tokens={self.max_tokens}|strategy={self.strategy}"
            f"|batch={self.batch_size}|maxchars={self.max_input_chars}"
            f"|json_mode={self.json_mode}|extra={extra}|key={key_fp}"
        )

    def _http_client(self) -> httpx.Client:
        client = self.__dict__.get("_shared_client")
        if client is None:
            with self._client_lock:
                client = self.__dict__.get("_shared_client")
                if client is None:
                    from pageglyph.core.netguard import PinnedHTTPTransport

                    client = httpx.Client(
                        transport=PinnedHTTPTransport(allow_private=self._allow_private_fetch),
                        timeout=self.timeout_s,
                        trust_env=False,
                    )
                    self.__dict__["_shared_client"] = client
        return client

    def close(self) -> None:
        client = self.__dict__.pop("_shared_client", None)
        if client is not None:
            client.close()

    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        api_key: str = "",
        timeout_s: float = 120.0,
        temperature: float = 0.1,
        max_tokens: int = 2048,
        extra_body: dict[str, Any] | None = None,
        batch_size: int = 16,
        max_input_chars: int = 12000,
        strategy: str = "batched-json",
        allow_external: bool = True,
        provider_label: str | None = None,
        json_mode: bool = False,
        prompt_profile: str = "",
        allow_private_fetch: bool | None = None,
        metrics: Metrics | None = None,
    ) -> None:
        self.base_url = base_url
        self.model = model
        self.api_key = api_key
        self.timeout_s = timeout_s
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.extra_body = dict(extra_body or {})
        self.batch_size = max(1, batch_size)
        self.max_input_chars = max(500, max_input_chars)
        self.strategy = strategy
        self.allow_external = allow_external
        self.json_mode = json_mode
        self._allow_private_fetch = (
            is_local_url(base_url) if allow_private_fetch is None else allow_private_fetch
        )
        self._client_lock = threading.Lock()
        self.prompt_profile = prompt_profile or ("hymt" if is_hymt_model(model) else "generic")
        self._metrics = metrics
        self._circuit_breaker = CircuitBreaker(threshold=5)
        # Gemma 4 enables thinking by default.  Translation wants the answer,
        # not a reasoning trace (and a small token budget can otherwise return
        # an empty string).  Ollama's OpenAI surface honours this field.
        if "gemma4" in model.lower() or "gemma-4" in model.lower():
            self.extra_body.setdefault("reasoning_effort", "none")
        if provider_label:
            self.name = provider_label
        if not allow_external and not is_local_url(base_url):
            raise TranslationError(
                f"refusing non-local translation host {urlparse(base_url).hostname!r}; "
                "set translate.allow_external=true to opt in"
            )

    def _translate(self, request: TranslationRequest) -> TranslationResult:
        if self.strategy == "single":
            return self._translate_single(request)
        chunks = chunk_segments(
            request.texts, request.segment_ids, self.batch_size, self.max_input_chars
        )
        outputs: list[str] = []
        usage: dict[str, int] = {}
        for chunk, chunk_ids in chunks:
            chunk_request = TranslationRequest(
                texts=chunk,
                source_lang=request.source_lang,
                target_lang=request.target_lang,
                context=request.context,
                glossary=request.glossary,
                segment_ids=chunk_ids,
            )
            try:
                result = self._translate_batch(chunk_request)
                outputs.extend(result.texts)
                for key, value in result.usage.items():
                    usage[key] = usage.get(key, 0) + value
            except TranslationError as exc:
                log.warning("batch translation failed, retrying segment by segment: %s", exc)
                for text in chunk:
                    single = self._chat(
                        self.single_prompt(
                            text,
                            TranslationRequest(
                                texts=[text],
                                source_lang=request.source_lang,
                                target_lang=request.target_lang,
                                context=request.context,
                                glossary=request.glossary,
                            ),
                        )
                    )
                    outputs.append(single[0].strip())
                    usage["segments"] = usage.get("segments", 0) + 1
        return TranslationResult(texts=outputs, engine=self.name, model=self.model, usage=usage)

    def _translate_single(self, request: TranslationRequest) -> TranslationResult:
        outputs: list[str] = []
        usage: dict[str, int] = {}
        for text in request.texts:
            prompt = self.single_prompt(
                text,
                TranslationRequest(
                    texts=[text],
                    source_lang=request.source_lang,
                    target_lang=request.target_lang,
                    context=request.context,
                    glossary=request.glossary,
                ),
            )
            outputs.append(self._chat(prompt)[0].strip())
            usage["segments"] = usage.get("segments", 0) + 1
        return TranslationResult(texts=outputs, engine=self.name, model=self.model, usage=usage)

    def _translate_batch(self, request: TranslationRequest) -> TranslationResult:
        prompt = self.batch_prompt(request)
        content, raw_usage = self._chat(prompt, want_json=self.json_mode)
        try:
            translations = parse_json_translations(
                content, len(request.texts), expected_ids=request.segment_ids
            )
        except ValueError as exc:
            raise TranslationError(f"malformed batch response: {exc}") from exc
        return TranslationResult(
            texts=translations,
            engine=self.name,
            model=self.model,
            usage={
                "segments": len(request.texts),
                **{k: int(v) for k, v in raw_usage.items() if isinstance(v, int)},
            },
        )

    def _chat(self, prompt: Any, *, want_json: bool = False) -> tuple[str, dict[str, Any]]:
        messages: list[dict[str, Any]] = []
        if prompt.system:
            messages.append({"role": "system", "content": prompt.system})
        messages.append({"role": "user", "content": prompt.user})
        data = self._request(messages, want_json=want_json)
        message = data["choices"][0]["message"]
        content = message.get("content") or ""
        if isinstance(content, list):
            content = "".join(part.get("text", "") for part in content if isinstance(part, dict))
        if not str(content).strip():
            raise TranslationError("translation model returned an empty response")
        usage = dict(data.get("usage") or {})
        for key in ("http_ms", "retry_ms", "http_attempts"):
            value = data.pop(f"_pg_{key}", None)
            if value is not None:
                usage[key] = int(value)
        return str(content), usage

    def chat(self, messages: list[dict[str, Any]], **options: Any) -> dict[str, Any]:
        data = self._request(
            messages,
            temperature=options.get("temperature", self.temperature),
            max_tokens=options.get("max_tokens", self.max_tokens),
            want_json=bool(options.get("response_format")),
        )
        message = data["choices"][0].get("message") or {}
        content = message.get("content") or ""
        if isinstance(content, list):
            content = "".join(part.get("text", "") for part in content if isinstance(part, dict))
        return {
            "content": str(content),
            "usage": data.get("usage") or {},
            "model": data.get("model") or self.model,
            "finish_reason": data["choices"][0].get("finish_reason", "stop"),
        }

    def _request(
        self,
        messages: list[dict[str, Any]],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
        want_json: bool = False,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": self.temperature if temperature is None else temperature,
            "max_tokens": self.max_tokens if max_tokens is None else max_tokens,
            "stream": False,
        }
        payload.update(self.extra_body)
        payload["model"] = self.model
        payload["messages"] = messages
        if want_json:
            payload.setdefault("response_format", {"type": "json_object"})
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        url = chat_endpoint(self.base_url)
        if self._circuit_breaker.is_open:
            raise TranslationError(
                f"{self.name} circuit breaker open after {self._circuit_breaker.consecutive_failures} consecutive failures"
            )
        last_error: Exception | None = None
        http_ms = 0.0
        retry_ms = 0.0
        for attempt in range(3):
            started = time.perf_counter()
            try:
                response = self._http_client().post(url, headers=headers, json=payload)
                http_ms += (time.perf_counter() - started) * 1000
                if response.status_code in {429, 500, 502, 503, 504} and attempt < 2:
                    delay = float(response.headers.get("Retry-After", "1") or 1)
                    sleep_s = min(delay, 10)
                    retry_ms += sleep_s * 1000
                    time.sleep(sleep_s)
                    continue
                response.raise_for_status()
                body = response.json()
                if isinstance(body, dict):
                    body["_pg_http_ms"] = round(http_ms)
                    body["_pg_retry_ms"] = round(retry_ms)
                    body["_pg_http_attempts"] = attempt + 1
                # Record metrics on success
                if self._metrics is not None:
                    self._metrics.inc("translate_requests_total")
                    self._metrics.observe("translate_http_duration", http_ms / 1000.0)
                    if retry_ms > 0:
                        self._metrics.inc("translate_retries_total", attempt)
                        self._metrics.observe("translate_retry_duration", retry_ms / 1000.0)
                self._circuit_breaker.record_success()
                return body
            except (httpx.HTTPError, KeyError, ValueError) as exc:
                last_error = exc
                if attempt < 2:
                    delay = 0.5 * (attempt + 1)
                    retry_ms += delay * 1000
                    time.sleep(delay)
                    continue
        # Record metrics on failure
        if self._metrics is not None:
            self._metrics.inc("translate_requests_total")
            self._metrics.inc("translate_errors_total")
            self._metrics.observe("translate_http_duration", http_ms / 1000.0)
            if retry_ms > 0:
                self._metrics.inc("translate_retries_total", 2)
                self._metrics.observe("translate_retry_duration", retry_ms / 1000.0)
        self._circuit_breaker.record_failure()
        if isinstance(last_error, httpx.HTTPStatusError):
            body = last_error.response.text[:300]
            raise TranslationError(
                f"{self.name} HTTP {last_error.response.status_code}: {body}"
            ) from last_error
        raise TranslationError(f"{self.name} request failed: {last_error}") from last_error
