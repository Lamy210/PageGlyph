"""Apple MLX in-process translator.

Loads a 4-bit MLX model on Apple Silicon and runs inference in-process: no
daemon, no network, unified memory.  The model is loaded lazily on first use
and generation is serialised because MLX is not thread-safe.

Recommended models:
- ``mlx-community/Qwen3-4B-Instruct-2507-4bit`` (Apache-2.0, general)
- ``mlx-community/Hunyuan-MT-7B-4bit`` (translation-specialised; check licence)
"""

from __future__ import annotations

import hashlib
import logging
import threading
from collections import OrderedDict
from typing import Any

from pageglyph.core.prompts import is_hymt_model
from pageglyph.core.types import TranslationRequest, TranslationResult

from .base import (
    TranslationError,
    Translator,
    chunk_segments,
    parse_json_translations,
)

log = logging.getLogger(__name__)

DEFAULT_MLX_MODEL = "mlx-community/Qwen3-4B-Instruct-2507-4bit"

#: Maximum number of system-prompt KV caches to retain.  Each cache holds the
#: mutable KV state that ``mlx_lm.generate`` populates on first use and reuses
#: on subsequent calls with the same system prompt.
_MAX_PROMPT_CACHES = 8


class MLXTranslator(Translator):
    name = "mlx"
    supports_segment_ids = True

    @property
    def cache_identity(self) -> str:
        return (
            f"{super().cache_identity}|temp={self.temperature}"
            f"|max_tokens={self.max_tokens}|strategy={self.strategy}"
            f"|batch={self.batch_size}|maxchars={self.max_input_chars}"
        )

    def __init__(
        self,
        *,
        model: str = "",
        temperature: float = 0.1,
        max_tokens: int = 2048,
        batch_size: int = 12,
        max_input_chars: int = 8000,
        strategy: str = "batched-json",
        lazy: bool = True,
    ) -> None:
        self.model = model or DEFAULT_MLX_MODEL
        self.prompt_profile = "hymt" if is_hymt_model(self.model) else "generic"
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.batch_size = max(1, batch_size)
        self.max_input_chars = max_input_chars
        self.strategy = strategy
        self._model: Any = None
        self._tokenizer: Any = None
        self._lock = threading.Lock()
        self._loaded = False
        #: LRU map from SHA-256(system_prompt)[:16] → mutable KV cache list.
        self._prompt_caches: OrderedDict[str, list[Any]] = OrderedDict()
        if not lazy:
            self._ensure_loaded()

    @property
    def available(self) -> bool:
        try:
            import mlx.core  # noqa: F401
            import mlx_lm  # noqa: F401
        except Exception:
            return False
        return True

    def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        with self._lock:
            if self._loaded:
                return
            from mlx_lm import load

            log.info("loading MLX model %s (first run downloads weights)", self.model)
            model, tokenizer = load(self.model)
            self._model = model
            self._tokenizer = tokenizer
            self._loaded = True

    def _translate(self, request: TranslationRequest) -> TranslationResult:
        if self.strategy == "single":
            return self._translate_single(request)
        outputs: list[str] = []
        chunks = chunk_segments(
            request.texts, request.segment_ids, self.batch_size, self.max_input_chars
        )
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
                content = self._generate(
                    self.batch_prompt(chunk_request).system, self.batch_prompt(chunk_request).user
                )
                outputs.extend(parse_json_translations(content, len(chunk), expected_ids=chunk_ids))
            except Exception as exc:
                log.warning("MLX batch failed, falling back to single segments: %s", exc)
                for text in chunk:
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
                    outputs.append(self._generate(prompt.system, prompt.user).strip())
        return TranslationResult(
            texts=outputs,
            engine=self.name,
            model=self.model,
            usage={"segments": len(request.texts)},
        )

    def _translate_single(self, request: TranslationRequest) -> TranslationResult:
        outputs: list[str] = []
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
            outputs.append(self._generate(prompt.system, prompt.user).strip())
        return TranslationResult(
            texts=outputs,
            engine=self.name,
            model=self.model,
            usage={"segments": len(request.texts)},
        )

    def chat(self, messages: list[dict[str, Any]], **options: Any) -> dict[str, Any]:
        if not self.available:
            raise TranslationError("MLX is not installed")
        self._ensure_loaded()
        from mlx_lm import generate

        try:
            prompt = self._tokenizer.apply_chat_template(
                messages,
                add_generation_prompt=True,
                enable_thinking=False,
                tokenize=False,
            )
        except TypeError:
            prompt = self._tokenizer.apply_chat_template(
                messages, add_generation_prompt=True, tokenize=False
            )
        with self._lock:
            text = generate(
                self._model,
                self._tokenizer,
                prompt=prompt,
                max_tokens=int(options.get("max_tokens", self.max_tokens)),
                verbose=False,
                temp=float(options.get("temperature", self.temperature)),
                top_p=0.9,
            )
        return {
            "content": text,
            "usage": {},
            "model": self.model,
            "finish_reason": "stop",
        }

    def _get_prompt_cache(self, system: str) -> list[Any]:
        """Return a reusable KV cache list for *system*, evicting LRU if needed."""
        key = hashlib.sha256(system.encode()).hexdigest()[:16]
        if key in self._prompt_caches:
            self._prompt_caches.move_to_end(key)
            return self._prompt_caches[key]
        while len(self._prompt_caches) >= _MAX_PROMPT_CACHES:
            self._prompt_caches.popitem(last=False)
        cache: list[Any] = []
        self._prompt_caches[key] = cache
        return cache

    def _generate(self, system: str, user: str) -> str:
        if not self.available:
            raise TranslationError(
                "MLX is not installed. Install with `pip install 'pageglyph[mlx]'` "
                "or use Ollama instead."
            )
        self._ensure_loaded()
        from mlx_lm import generate

        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": user})
        try:
            prompt = self._tokenizer.apply_chat_template(
                messages, add_generation_prompt=True, enable_thinking=False, tokenize=False
            )
        except TypeError:
            prompt = self._tokenizer.apply_chat_template(
                messages, add_generation_prompt=True, tokenize=False
            )
        # Reuse KV state for repeated system prompts.  The cache is a mutable
        # list that mlx_lm.populate/generate fills on first call and reads on
        # subsequent calls, skipping the prefill phase for the system tokens.
        with self._lock:
            prompt_cache = self._get_prompt_cache(system) if system else None
            try:
                text = generate(
                    self._model,
                    self._tokenizer,
                    prompt=prompt,
                    max_tokens=self.max_tokens,
                    verbose=False,
                    temp=self.temperature,
                    top_p=0.9,
                    prompt_cache=prompt_cache,
                )
            except TypeError:
                # Older mlx_lm without prompt_cache support — fall back.
                try:
                    text = generate(
                        self._model,
                        self._tokenizer,
                        prompt=prompt,
                        max_tokens=self.max_tokens,
                        verbose=False,
                        temp=self.temperature,
                        top_p=0.9,
                    )
                except TypeError:
                    text = generate(
                        self._model,
                        self._tokenizer,
                        prompt=prompt,
                        max_tokens=self.max_tokens,
                        verbose=False,
                    )
        if not text.strip():
            raise TranslationError("MLX returned an empty response")
        return text
