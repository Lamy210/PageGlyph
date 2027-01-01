"""Translator factory and auto-detection."""

from __future__ import annotations

import json
import logging
import threading
from typing import Any

from pageglyph.config import TranslateSettings

from .base import TranslationError, Translator

log = logging.getLogger(__name__)

_lock = threading.Lock()
_cache: dict[str, Translator] = {}


def build_translator(
    settings: TranslateSettings,
    *,
    use_cache: bool = True,
    metrics: object | None = None,
) -> Translator:
    key = _settings_key(settings)
    if use_cache:
        with _lock:
            cached = _cache.get(key)
            if cached is not None:
                return cached
    translator = _build(settings, metrics=metrics)
    if use_cache:
        with _lock:
            _cache[key] = translator
    return translator


def _build(settings: TranslateSettings, *, metrics: object | None = None) -> Translator:
    provider = settings.provider.lower().strip()
    if provider in {"none", "identity", "off"}:
        from .identity import IdentityTranslator

        return IdentityTranslator()
    if provider == "mlx":
        from .mlx import MLXTranslator

        return MLXTranslator(
            model=settings.model,
            temperature=settings.temperature,
            max_tokens=settings.max_tokens,
            batch_size=settings.batch_size,
            max_input_chars=settings.max_input_chars,
            strategy=settings.strategy,
        )
    if provider == "ollama":
        from .ollama import OllamaTranslator

        host = settings.base_url or "http://127.0.0.1:11434"
        return OllamaTranslator(
            host=host,
            model=settings.model,
            metrics=metrics,
            **settings_kwargs(settings),
        )
    if provider in {"openai", "lmstudio", "vllm", "openai-compatible"}:
        from .openai_compat import OpenAICompatibleTranslator

        if not settings.base_url:
            raise TranslationError("translate.base_url is required for the OpenAI provider")
        if not settings.model:
            raise TranslationError("translate.model is required for the OpenAI provider")
        return OpenAICompatibleTranslator(
            base_url=settings.base_url,
            model=settings.model,
            api_key=settings.api_key.get_secret_value() if settings.api_key else "",
            allow_external=settings.allow_external,
            provider_label=provider if provider != "openai-compatible" else "openai",
            metrics=metrics,
            **settings_kwargs(settings),
        )
    if provider != "auto":
        raise TranslationError(f"unknown translation provider: {settings.provider!r}")

    # Auto: explicit base URL wins, then a running Ollama, then in-process MLX.
    if settings.base_url:
        from .openai_compat import OpenAICompatibleTranslator

        if not settings.model:
            raise TranslationError("translate.model is required when translate.base_url is set")
        return OpenAICompatibleTranslator(
            base_url=settings.base_url,
            model=settings.model,
            api_key=settings.api_key.get_secret_value() if settings.api_key else "",
            allow_external=settings.allow_external,
            metrics=metrics,
            **settings_kwargs(settings),
        )

    from .ollama import OllamaTranslator, ollama_available

    if ollama_available():
        try:
            return OllamaTranslator(
                model=settings.model, metrics=metrics, **settings_kwargs(settings)
            )
        except TranslationError as exc:
            log.info("Ollama detected but unusable: %s", exc)

    from .mlx import MLXTranslator

    mlx = MLXTranslator(
        model=settings.model,
        temperature=settings.temperature,
        max_tokens=settings.max_tokens,
        batch_size=settings.batch_size,
        max_input_chars=settings.max_input_chars,
        strategy=settings.strategy,
    )
    if mlx.available:
        return mlx
    raise TranslationError(
        "No translation backend is available. Start Ollama (`ollama serve`) with a model, "
        "install `pageglyph[mlx]`, or configure translate.provider=openai with a local "
        "OpenAI-compatible server."
    )


def settings_kwargs(settings: TranslateSettings) -> dict[str, Any]:
    return {
        "timeout_s": settings.timeout_s,
        "temperature": settings.temperature,
        "max_tokens": settings.max_tokens,
        "extra_body": settings.extra_body,
        "batch_size": settings.batch_size,
        "max_input_chars": settings.max_input_chars,
        "strategy": settings.strategy,
        "json_mode": settings.json_mode,
    }


def translator_from_imagetrans_apis(
    apis: str | None,
    settings: TranslateSettings,
    *,
    source_lang: str = "auto",
    target_lang: str = "en",
    allow_private: bool = True,
) -> Translator | None:
    """Build a per-request translator from ImageTrans' ``apis`` form field.

    The official extension can forward the desktop ChatGPT plugin config:
    ``{"chatGPT": {"host": "...", "key": "...", "model": "..."}}``.
    A host/key supplied explicitly by the client counts as an explicit opt-in.
    """
    if not apis:
        return None
    try:
        data = json.loads(apis)
    except json.JSONDecodeError:
        log.warning("ignoring malformed ImageTrans apis parameter")
        return None
    config = None
    if isinstance(data, dict):
        config = data.get("chatGPT") or data.get("chatgpt") or data.get("openai")
    if not isinstance(config, dict):
        return None
    host = str(config.get("host") or config.get("base_url") or "").strip()
    model = str(config.get("model") or "").strip()
    key = str(config.get("key") or config.get("api_key") or "").strip()
    if not host or not model:
        return None
    from pageglyph.core.netguard import FetchError, validate_public_url

    try:
        validate_public_url(host, allow_private=allow_private)
    except FetchError as exc:
        log.warning("rejecting ImageTrans apis host: %s", exc)
        return None
    from .openai_compat import OpenAICompatibleTranslator

    extra = config.get("extra_fields") or config.get("extra_body") or settings.extra_body
    if not isinstance(extra, dict):
        extra = {}
    return OpenAICompatibleTranslator(
        base_url=host,
        model=model,
        api_key=key,
        timeout_s=settings.timeout_s,
        temperature=settings.temperature,
        max_tokens=settings.max_tokens,
        extra_body=extra,
        batch_size=settings.batch_size,
        max_input_chars=settings.max_input_chars,
        strategy=settings.strategy,
        allow_external=True,
        allow_private_fetch=allow_private,
        json_mode=bool(config.get("json_mode", settings.json_mode)),
    )


def _settings_key(settings: TranslateSettings) -> str:
    return "|".join(
        [
            settings.provider,
            settings.base_url,
            settings.model,
            str(settings.allow_external),
            str(settings.batch_size),
            settings.strategy,
            str(settings.json_mode),
            str(settings.temperature),
            settings.api_key.get_secret_value()[:8] if settings.api_key else "",
        ]
    )
