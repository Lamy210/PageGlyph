"""OpenAI-compatible API for translation clients and ImageTrans plugins."""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, StreamingResponse
from starlette.datastructures import UploadFile

from pageglyph import __version__
from pageglyph.api.deps import (
    AuthDep,
    BodyTooLarge,
    PipelineDep,
    SettingsDep,
    progress_callback,
    run_cancellable,
    set_monitor_summary,
)
from pageglyph.core.jobs import JobCancelled, JobRejected
from pageglyph.core.lang import normalize
from pageglyph.translate.base import TranslationCancelled, TranslationError

log = logging.getLogger(__name__)

router = APIRouter(tags=["openai"])

_LOOPBACK = {"127.0.0.1", "::1", "localhost", "testclient"}


def _error(message: str, status_code: int = 502, kind: str = "upstream_error") -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"error": {"message": message, "type": kind, "code": None, "param": None}},
    )


@router.get("/v1/models")
async def models(pipeline: PipelineDep, auth: AuthDep) -> dict[str, Any]:
    del auth
    try:
        info = pipeline.engine_info()
        model = info.get("model") or "pageglyph"
        engine = info.get("translation") or "none"
    except Exception:
        model, engine = "pageglyph", "none"
    return {
        "object": "list",
        "data": [
            {
                "id": model,
                "object": "model",
                "created": 0,
                "owned_by": f"pageglyph/{engine}",
            }
        ],
    }


@router.post("/v1/chat/completions")
async def chat_completions(request: Request, pipeline: PipelineDep, auth: AuthDep):
    del auth
    try:
        body = await request.json()
    except BodyTooLarge:
        raise
    except Exception:
        return _error("invalid JSON body", 400, "invalid_request_error")
    messages = body.get("messages")
    if not isinstance(messages, list) or not messages:
        return _error("messages is required", 400, "invalid_request_error")
    stream = bool(body.get("stream"))
    progress_callback(request)("translate")
    try:
        translator = pipeline.translator
        result = await asyncio.wait_for(
            asyncio.to_thread(
                translator.chat,
                messages,
                temperature=body.get("temperature", pipeline.settings.translate.temperature),
                max_tokens=body.get("max_tokens", pipeline.settings.translate.max_tokens),
                response_format=body.get("response_format"),
            ),
            timeout=pipeline.settings.translate.timeout_s * 2,
        )
    except TranslationError as exc:
        return _error(str(exc))
    except TimeoutError:
        return _error("translation timed out", 504, "timeout")
    except Exception as exc:
        log.exception("chat completion failed")
        return _error(str(exc))
    content = str(result.get("content", ""))
    model = str(body.get("model") or result.get("model") or translator.model)
    progress_callback(request)("done")
    set_monitor_summary(request, engine=translator.name, model=translator.model, chars=len(content))
    completion_id = f"chatcmpl-{uuid.uuid4().hex[:24]}"
    created = int(time.time())
    usage = result.get("usage") or {}
    usage.setdefault("prompt_tokens", 0)
    usage.setdefault("completion_tokens", 0)
    if not usage.get("total_tokens"):
        usage["total_tokens"] = usage["prompt_tokens"] + usage["completion_tokens"]
    if not stream:
        return {
            "id": completion_id,
            "object": "chat.completion",
            "created": created,
            "model": model,
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": content},
                    "finish_reason": result.get("finish_reason", "stop"),
                }
            ],
            "usage": usage,
        }

    def events():
        chunk_size = 48
        pieces = [content[i : i + chunk_size] for i in range(0, len(content), chunk_size)] or [""]
        for piece in pieces:
            payload = {
                "id": completion_id,
                "object": "chat.completion.chunk",
                "created": created,
                "model": model,
                "choices": [{"index": 0, "delta": {"content": piece}, "finish_reason": None}],
            }
            yield f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"
        final = {
            "id": completion_id,
            "object": "chat.completion.chunk",
            "created": created,
            "model": model,
            "choices": [
                {"index": 0, "delta": {}, "finish_reason": result.get("finish_reason", "stop")}
            ],
            "usage": usage,
        }
        yield f"data: {json.dumps(final, ensure_ascii=False)}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(events(), media_type="text/event-stream")


@router.post("/v1/translate")
async def translate(request: Request, pipeline: PipelineDep, auth: AuthDep) -> JSONResponse:
    del auth
    try:
        body = await request.json()
    except BodyTooLarge:
        raise
    except Exception:
        return _error("invalid JSON body", 400, "invalid_request_error")
    texts = body.get("texts")
    if isinstance(texts, str):
        texts = [texts]
    elif not isinstance(texts, list) or not all(isinstance(item, str) for item in texts):
        text = body.get("text")
        if not isinstance(text, str):
            return _error("texts or text is required", 400, "invalid_request_error")
        texts = [text]
    source_lang = normalize(body.get("source_lang") or body.get("sourceLang") or "auto")
    target_lang = normalize(
        body.get("target_lang") or body.get("targetLang") or pipeline.settings.translate.target_lang
    )
    glossary = body.get("glossary")
    if glossary is not None and not isinstance(glossary, dict):
        return _error("glossary must be an object", 400, "invalid_request_error")
    progress_callback(request)("translate")
    try:
        translations, translator, called = await run_cancellable(
            request,
            pipeline.translate_texts,
            texts,
            source_lang=source_lang,
            target_lang=target_lang,
            context=body.get("context") or "",
            use_cache=bool(body.get("cache", True)),
            glossary=glossary,
            timeout=pipeline.settings.translate.timeout_s * 2,
        )
    except (JobRejected, JobCancelled, TranslationCancelled):
        raise
    except TranslationError as exc:
        return _error(str(exc))
    except TimeoutError:
        return _error("translation timed out", 504, "timeout")
    progress_callback(request)("done")
    set_monitor_summary(
        request,
        cached=not called,
        engine=translator.name,
        model=translator.model,
        segments=len(texts),
    )
    return JSONResponse(
        {
            "translations": translations,
            "engine": translator.name,
            "model": translator.model,
            "sourceLang": source_lang,
            "targetLang": target_lang,
            "cached": not called,
        }
    )


@router.post("/v1/ocr")
async def ocr(
    request: Request, pipeline: PipelineDep, settings: SettingsDep, auth: AuthDep
) -> JSONResponse:
    del auth
    content_type = request.headers.get("content-type", "")
    data: str | bytes | None = None
    source_lang = "auto"
    if content_type.startswith("multipart/"):
        form = await request.form()
        upload = form.get("image") or form.get("file")
        if isinstance(upload, UploadFile):
            data = await upload.read()
        source_lang = str(form.get("source_lang") or form.get("sourceLang") or "auto")
    else:
        try:
            body = await request.json()
        except BodyTooLarge:
            raise
        except Exception:
            return _error("invalid JSON body", 400, "invalid_request_error")
        data = body.get("image") or body.get("src")
        source_lang = str(body.get("source_lang") or body.get("sourceLang") or "auto")
    if data is None:
        return _error("image is required", 400, "invalid_request_error")
    if isinstance(data, str) and not data.startswith(("data:", "http://", "https://")):
        try:
            local_file = Path(data).is_file()
        except OSError:
            local_file = False
        if local_file and (settings.server.public or request.client.host not in _LOOPBACK):
            return _error(
                "file paths are disabled for remote clients", 403, "invalid_request_error"
            )
    progress_callback(request)("ocr")
    try:
        from pageglyph.image.io import decode_image

        decoded = decode_image(data)
        result = await run_cancellable(
            request,
            pipeline.ocr_image,
            decoded,
            source_lang=source_lang,
            cache=False,
            timeout=pipeline.settings.server.request_timeout_s,
        )
    except (JobRejected, JobCancelled):
        raise
    except Exception as exc:
        return _error(str(exc), 400, "invalid_request_error")
    set_monitor_summary(request, engine=result.engine, lines=len(result.lines))
    return JSONResponse(
        {
            "engine": result.engine,
            "sourceLang": normalize(source_lang),
            "width": decoded.width,
            "height": decoded.height,
            "lines": [
                {
                    "text": line.text,
                    "confidence": round(line.score, 4),
                    "geometry": line.rect.to_dict(),
                    "polygon": line.polygon,
                    "direction": line.direction,
                }
                for line in result.lines
            ],
        }
    )


@router.get("/v1/health")
async def health(pipeline: PipelineDep) -> dict[str, Any]:
    return {"status": "ok", "version": __version__, "cache": pipeline.cache.stats()}
