"""Ollama backend (OpenAI-compatible endpoint with model discovery)."""

from __future__ import annotations

import logging
from typing import Any

import httpx

from pageglyph.core.prompts import is_hymt_model

from .base import TranslationError
from .openai_compat import OpenAICompatibleTranslator

log = logging.getLogger(__name__)

#: Preference order for automatic model discovery.
PREFERRED_MODELS = (
    "hy-mt3",
    "hy-mt3:1.8b",
    "hy-mt3:7b",
    "hunyuan-mt",
    "hunyuan-mt:7b",
    "qwen3:4b",
    "qwen3:8b",
    "qwen3",
    "qwen2.5:7b",
    "qwen2.5",
    "gemma3:4b",
    "gemma3:12b",
    "gemma3",
    "translategemma",
    "llama3.1:8b",
)


class OllamaTranslator(OpenAICompatibleTranslator):
    name = "ollama"

    def __init__(
        self,
        *,
        host: str = "http://127.0.0.1:11434",
        model: str = "",
        timeout_s: float = 180.0,
        temperature: float = 0.1,
        max_tokens: int = 2048,
        extra_body: dict[str, Any] | None = None,
        batch_size: int = 12,
        max_input_chars: int = 10000,
        strategy: str = "batched-json",
        json_mode: bool = False,
        metrics: object | None = None,
    ) -> None:
        self.ollama_host = host.rstrip("/")
        self._discovered = model or discover_model(self.ollama_host)
        if not self._discovered:
            raise TranslationError(
                "Ollama is running but no model is installed. Run "
                "`ollama pull hf.co/tencent/Hy-MT3-1.8B-GGUF:Q4_K_M` "
                "(or set translate.model)."
            )
        self._raw_template = is_hymt_model(self._discovered)
        super().__init__(
            base_url=self.ollama_host + "/v1",
            model=self._discovered,
            timeout_s=timeout_s,
            temperature=temperature,
            max_tokens=max_tokens,
            extra_body=extra_body,
            batch_size=batch_size,
            max_input_chars=max_input_chars,
            strategy=strategy,
            allow_external=False,
            provider_label="ollama",
            json_mode=json_mode,
            prompt_profile="hymt" if self._raw_template else "",
            metrics=metrics,
        )

    # -- Hy-MT3 raw-template support ---------------------------------
    def _chat(self, prompt: Any, *, want_json: bool = False) -> tuple[str, dict[str, Any]]:
        if not self._raw_template:
            return super()._chat(prompt, want_json=want_json)
        content, usage = self._generate_raw(prompt.user)
        return content, usage

    def chat(self, messages: list[dict[str, Any]], **options: Any) -> dict[str, Any]:
        if not self._raw_template:
            return super().chat(messages, **options)
        user = ""
        for message in messages:
            if message.get("role") == "user":
                user = str(message.get("content", ""))
        content, usage = self._generate_raw(user)
        return {
            "content": content,
            "usage": usage,
            "model": self.model,
            "finish_reason": "stop",
        }

    def _generate_raw(self, user: str) -> tuple[str, dict[str, int]]:
        # Special markers from the official chat_template.jinja.  The GGUF
        # metadata that Ollama generates for Hy-MT3 is malformed, so PageGlyph
        # supplies the template itself and uses /api/generate raw mode.
        prompt = f"<｜hy_begin▁of▁sentence｜><｜hy_User｜>{user}<｜hy_Assistant｜>"
        payload = {
            "model": self.model,
            "prompt": prompt,
            "raw": True,
            "stream": False,
            "options": {
                "temperature": self.temperature,
                "top_p": 0.6,
                "num_predict": self.max_tokens,
                "stop": ["<｜hy_place▁holder▁no▁8｜>", "<｜hy_end▁of▁sentence｜>"],
            },
        }
        response = self._http_client().post(self.ollama_host + "/api/generate", json=payload)
        response.raise_for_status()
        body = response.json()
        text = str(body.get("response", "")).strip()
        if not text:
            raise TranslationError("Ollama returned an empty response")
        usage: dict[str, int] = {}
        for key, label in (
            ("load_duration", "load_ms"),
            ("prompt_eval_duration", "prompt_eval_ms"),
            ("eval_duration", "eval_ms"),
            ("total_duration", "total_ms"),
        ):
            value = body.get(key)
            if isinstance(value, (int, float)):
                usage[label] = round(float(value) / 1_000_000)
        for key in ("prompt_eval_count", "eval_count"):
            value = body.get(key)
            if isinstance(value, (int, float)):
                usage[key] = int(value)
        return text, usage


def discover_model(host: str) -> str:
    try:
        with httpx.Client(timeout=3.0, trust_env=False) as client:
            response = client.get(host.rstrip("/") + "/api/tags")
        response.raise_for_status()
        names = [str(item.get("name", "")) for item in response.json().get("models", [])]
    except Exception as exc:
        log.debug("ollama discovery failed: %s", exc)
        return ""
    if not names:
        return ""
    for preferred in PREFERRED_MODELS:
        for name in names:
            base = name.split(":")[0]
            if name == preferred or base == preferred:
                return name
    return names[0]


def ollama_available(host: str = "http://127.0.0.1:11434") -> bool:
    try:
        with httpx.Client(timeout=1.5, trust_env=False) as client:
            return client.get(host.rstrip("/") + "/api/tags").status_code == 200
    except Exception:
        return False
