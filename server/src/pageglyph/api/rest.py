"""PageGlyph-native JSON API used by the browser extension and web UI."""

from __future__ import annotations

import asyncio
import base64
import io
import json
import logging
import zipfile
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import JSONResponse, Response
from starlette.datastructures import UploadFile as StarletteUploadFile

from pageglyph import __version__
from pageglyph.api.deps import (
    AuthDep,
    PipelineDep,
    SettingsDep,
    progress_callback,
    set_monitor_summary,
)
from pageglyph.core.lang import normalize
from pageglyph.image.io import ImageDecodeError, decode_image
from pageglyph.pdf.translate import PdfError, translate_pdf
from pageglyph.translate.base import TranslationError

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1", tags=["pageglyph"])


def _loopback(request: Request) -> bool:
    host = request.client.host if request.client else ""
    return host in {"127.0.0.1", "::1", "localhost", "testclient"}


def _remote_path(data: str | bytes | None, request: Request) -> bool:
    if not isinstance(data, str) or data.startswith(("data:", "http://", "https://")):
        return False
    try:
        return Path(data).is_file() and not _loopback(request)
    except OSError:
        return False


def _error(
    message: str, status_code: int = 400, kind: str = "invalid_request_error"
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"error": {"message": message, "type": kind}},
    )


@router.get("/health")
async def health(pipeline: PipelineDep) -> dict[str, Any]:
    return {
        "status": "ok",
        "name": "PageGlyph",
        "version": __version__,
        "ocr": pipeline.ocr.name,
        "translation": pipeline.translator.name,
        "model": pipeline.translator.model,
    }


@router.get("/config")
async def config(settings: SettingsDep, auth: AuthDep) -> dict[str, Any]:
    del auth
    return {
        "version": __version__,
        "server": {
            "host": settings.server.host,
            "port": settings.server.port,
            "public": settings.server.public,
            "token_required": bool(settings.server.api_token),
        },
        "ocr": {"provider": settings.ocr.provider, "languages": settings.ocr.languages},
        "translate": {
            "provider": settings.translate.provider,
            "model": settings.translate.model,
            "source_lang": settings.translate.source_lang,
            "target_lang": settings.translate.target_lang,
        },
        "cache": {"enabled": settings.cache.enabled},
        "privacy": {"external_calls": settings.translate.allow_external},
    }


@router.post("/translate/text")
async def translate_text(request: Request, pipeline: PipelineDep, auth: AuthDep) -> JSONResponse:
    del auth
    try:
        body = await request.json()
    except Exception:
        return _error("invalid JSON body")
    texts = body.get("texts")
    if isinstance(texts, str):
        texts = [texts]
    if not isinstance(texts, list) or not all(isinstance(item, str) for item in texts):
        return _error("texts must be a string or an array of strings")
    if len(texts) > 1000:
        return _error("at most 1000 segments per request", 413)
    source_lang = normalize(body.get("sourceLang") or body.get("source_lang") or "auto")
    target_lang = normalize(
        body.get("targetLang") or body.get("target_lang") or pipeline.settings.translate.target_lang
    )
    progress = progress_callback(request)
    progress("translate")
    try:
        translations, translator, called = await asyncio.wait_for(
            asyncio.to_thread(
                pipeline.translate_texts,
                texts,
                source_lang=source_lang,
                target_lang=target_lang,
                context=body.get("context") or "",
                use_cache=bool(body.get("cache", True)),
            ),
            timeout=pipeline.settings.translate.timeout_s * 2,
        )
    except TranslationError as exc:
        return _error(str(exc), 502, "translation_error")
    except TimeoutError:
        return _error("translation timed out", 504, "timeout")
    progress("done")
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


@router.post("/translate/image")
async def translate_image(
    request: Request,
    pipeline: PipelineDep,
    auth: AuthDep,
) -> JSONResponse:
    del auth
    content_type = request.headers.get("content-type", "")
    data: str | bytes | None = None
    source_lang = "auto"
    target_lang = ""
    without_image = False
    output_format: str | None = None
    if content_type.startswith("multipart/"):
        form = await request.form()
        upload = form.get("image") or form.get("file")
        if isinstance(upload, StarletteUploadFile):
            data = await upload.read()
        source_lang = str(form.get("sourceLang") or form.get("source_lang") or "auto")
        target_lang = str(form.get("targetLang") or form.get("target_lang") or "")
        without_image = str(form.get("withoutImage") or "").lower() == "true"
        output_format = str(form.get("format") or "") or None
    else:
        try:
            body = await request.json()
        except Exception:
            return _error("invalid JSON body")
        data = body.get("image") or body.get("src")
        source_lang = str(body.get("sourceLang") or body.get("source_lang") or "auto")
        target_lang = str(body.get("targetLang") or body.get("target_lang") or "")
        without_image = bool(body.get("withoutImage", False))
        output_format = body.get("format")
    if data is None:
        return _error("image is required")
    if _remote_path(data, request):
        return _error("file paths are disabled for remote clients", 403, "forbidden")
    try:
        result = await asyncio.wait_for(
            asyncio.to_thread(
                pipeline.translate_image,
                data,
                source_lang=source_lang,
                target_lang=target_lang,
                without_image=without_image,
                output_format=output_format,
                progress=progress_callback(request),
            ),
            timeout=pipeline.settings.server.request_timeout_s,
        )
    except ImageDecodeError as exc:
        return _error(str(exc))
    except TranslationError as exc:
        return _error(str(exc), 502, "translation_error")
    except TimeoutError:
        return _error("image translation timed out", 504, "timeout")
    set_monitor_summary(
        request,
        cached=result.cached,
        engine=result.engine,
        model=result.model,
        boxes=len(result.groups),
        elapsedMs=result.elapsed_ms,
    )
    payload: dict[str, Any] = {
        "success": True,
        "width": result.width,
        "height": result.height,
        "sourceLang": result.source_lang,
        "targetLang": result.target_lang,
        "engine": result.engine,
        "model": result.model,
        "elapsedMs": result.elapsed_ms,
        "imgMap": result.img_map(),
    }
    if result.image and not without_image:
        payload["image"] = base64.b64encode(result.image).decode("ascii")
        payload["mediaType"] = result.media_type
    return JSONResponse(payload)


@router.post("/ocr")
async def ocr(
    pipeline: PipelineDep,
    auth: AuthDep,
    image: UploadFile | None = File(default=None),
    source_lang: str = Form(default="auto", alias="sourceLang"),
) -> JSONResponse:
    del auth
    if image is None:
        return _error("image file is required")
    try:
        decoded = decode_image(await image.read())
        result = await asyncio.to_thread(
            pipeline.ocr_image, decoded, source_lang=source_lang, cache=False
        )
    except Exception as exc:
        return _error(str(exc))
    return JSONResponse(
        {
            "engine": result.engine,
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


@router.post("/translate/pdf")
async def pdf_translate(
    request: Request,
    pipeline: PipelineDep,
    settings: SettingsDep,
    auth: AuthDep,
    file: UploadFile = File(...),
    source_lang: str = Form(default="auto", alias="sourceLang"),
    target_lang: str = Form(default="", alias="targetLang"),
    dpi: int | None = Form(default=None),
) -> Response:
    del auth
    data = await file.read()
    if len(data) > settings.server.max_upload_mb * 1024 * 1024:
        return _error("PDF is too large", 413)
    try:
        output, pages = await asyncio.wait_for(
            asyncio.to_thread(
                translate_pdf,
                data,
                pipeline,
                settings,
                source_lang=source_lang,
                target_lang=target_lang,
                dpi=dpi,
                progress=lambda done, total: progress_callback(request)("pdf", done, total),
            ),
            timeout=settings.server.request_timeout_s * 4,
        )
    except PdfError as exc:
        return _error(str(exc))
    except Exception as exc:
        log.exception("PDF translation failed")
        return _error(str(exc), 500, "pdf_error")
    set_monitor_summary(request, pages=len(pages), boxes=sum(page.boxes for page in pages))
    return Response(
        content=output,
        media_type="application/pdf",
        headers={
            "Content-Disposition": 'attachment; filename="pageglyph-translated.pdf"',
            "X-PageGlyph-Pages": str(len(pages)),
            "X-PageGlyph-Boxes": str(sum(page.boxes for page in pages)),
        },
    )


@router.post("/translate/batch")
async def translate_batch(
    request: Request,
    pipeline: PipelineDep,
    settings: SettingsDep,
    auth: AuthDep,
    files: list[UploadFile] = File(...),
    source_lang: str = Form(default="auto", alias="sourceLang"),
    target_lang: str = Form(default="", alias="targetLang"),
) -> Response:
    del auth
    if len(files) > 50:
        return _error("at most 50 images per batch", 413)
    summary: list[dict[str, Any]] = []
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for index, upload in enumerate(files):
            progress_callback(request)("batch", index, len(files))
            raw = await upload.read()
            if len(raw) > settings.server.max_upload_mb * 1024 * 1024:
                summary.append({"file": upload.filename, "success": False, "error": "too large"})
                continue
            try:
                result = await asyncio.to_thread(
                    pipeline.translate_image,
                    raw,
                    source_lang=source_lang,
                    target_lang=target_lang,
                )
            except Exception as exc:
                summary.append({"file": upload.filename, "success": False, "error": str(exc)})
                continue
            extension = "jpg" if result.media_type == "image/jpeg" else "png"
            name = f"{index + 1:04d}-{Path(upload.filename or 'image').stem}.{extension}"
            zf.writestr(name, result.image)
            summary.append(
                {
                    "file": upload.filename,
                    "output": name,
                    "success": True,
                    "boxes": len(result.groups),
                    "elapsedMs": result.elapsed_ms,
                }
            )
        zf.writestr("results.json", json.dumps(summary, ensure_ascii=False, indent=2))
    set_monitor_summary(request, pages=len(summary), files=len(files))
    return Response(
        content=archive.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="pageglyph-batch.zip"'},
    )


@router.get("/status")
async def status(request: Request, pipeline: PipelineDep, auth: AuthDep) -> JSONResponse:
    del auth
    monitor = request.app.state.monitor
    data = monitor.snapshot()
    data.update(
        {
            "status": "ok",
            "version": __version__,
            "ocr": pipeline.ocr.name,
            "translation": pipeline.translator.name,
            "model": pipeline.translator.model,
            "cache": pipeline.cache.stats(),
        }
    )
    return JSONResponse(data)


@router.get("/cache/stats")
async def cache_stats(pipeline: PipelineDep, auth: AuthDep) -> dict[str, Any]:
    del auth
    return pipeline.cache.stats()


@router.post("/cache/clear")
async def cache_clear(pipeline: PipelineDep, auth: AuthDep) -> dict[str, Any]:
    del auth
    pipeline.cache.clear()
    return {"success": True, "stats": pipeline.cache.stats()}
