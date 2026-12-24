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
from urllib.parse import urljoin

import httpx
from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import JSONResponse, Response
from starlette.datastructures import UploadFile as StarletteUploadFile

from pageglyph import __version__
from pageglyph.api.deps import (
    AdminDep,
    AuthDep,
    BodyTooLarge,
    JobAuthDep,
    PipelineDep,
    SettingsDep,
    details_callback,
    progress_callback,
    record_timings,
    run_cancellable,
    set_monitor_summary,
)
from pageglyph.core import models as model_registry
from pageglyph.core.classify import classify_image
from pageglyph.core.fields import extract_fields
from pageglyph.core.grouping import group_lines
from pageglyph.core.jobs import JobCancelled, JobRejected
from pageglyph.core.lang import normalize
from pageglyph.core.netguard import (
    FetchError,
    blocked_address,
    pinned_async_client,
    validate_peer,
    validate_public_url,
)
from pageglyph.core.pipeline import Pipeline
from pageglyph.image.analysis import analyze_image
from pageglyph.image.debug import annotate
from pageglyph.image.io import ImageDecodeError, decode_image, sniff_image_type
from pageglyph.pdf.jobs import TERMINAL
from pageglyph.pdf.translate import PdfError, translate_pdf
from pageglyph.translate.base import TranslationCancelled, TranslationError

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1", tags=["pageglyph"])


def _engines(pipeline: Pipeline) -> dict[str, str]:
    try:
        return pipeline.engine_info()
    except Exception:
        return {"ocr": "unavailable", "translation": "unavailable", "model": ""}


def _loopback(request: Request) -> bool:
    host = request.client.host if request.client else ""
    return host in {"127.0.0.1", "::1", "localhost", "testclient"}


def _remote_path(data: str | bytes | None, request: Request) -> bool:
    if not isinstance(data, str) or data.startswith(("data:", "http://", "https://")):
        return False
    try:
        if not Path(data).is_file():
            return False
    except OSError:
        return False
    settings = request.app.state.settings
    if settings.server.public:
        # Behind a loopback reverse proxy every remote request looks local.
        return True
    return not _loopback(request)


def _error(
    message: str, status_code: int = 400, kind: str = "invalid_request_error"
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"error": {"message": message, "type": kind}},
    )


#: Backwards-compatible names used by tests and the image endpoint.
ImageFetchError = FetchError
_blocked_address = blocked_address


def validate_image_url(url: str, *, allow_private: bool = False) -> str:
    return validate_public_url(url, allow_private=allow_private, schemes=("http", "https"))


async def _download_image(url: str, settings: Any, *, referer: str = "") -> tuple[bytes, str]:
    """Fetch an image with manual redirects, size and content-type checks."""
    limit = max(1, settings.server.max_upload_mb) * 1024 * 1024
    timeout = min(float(settings.server.request_timeout_s), 20.0)
    headers = {"User-Agent": "PageGlyph image fetcher"}
    if referer and "\r" not in referer and "\n" not in referer:
        headers["Referer"] = referer
    async with pinned_async_client(
        allow_private=settings.server.allow_private_image_fetch, timeout=timeout
    ) as client:
        current = url
        for _ in range(4):
            await asyncio.to_thread(
                validate_image_url,
                current,
                allow_private=settings.server.allow_private_image_fetch,
            )
            try:
                async with client.stream("GET", current, headers=headers) as response:
                    validate_peer(
                        response.extensions,
                        allow_private=settings.server.allow_private_image_fetch,
                    )
                    if response.is_redirect:
                        location = response.headers.get("location")
                        if not location:
                            raise ImageFetchError("image redirect has no location", 502)
                        current = urljoin(current, location)
                        continue
                    if response.status_code >= 400:
                        raise ImageFetchError(
                            f"image fetch returned HTTP {response.status_code}", 502
                        )
                    media_type = (
                        response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
                    )
                    if (
                        media_type
                        and not media_type.startswith("image/")
                        and media_type not in {"application/octet-stream", "binary/octet-stream"}
                    ):
                        raise ImageFetchError("remote URL is not an image", 415)
                    declared = response.headers.get("content-length")
                    if declared and declared.isdigit() and int(declared) > limit:
                        raise ImageFetchError("image is too large", 413)
                    buffer = bytearray()
                    async for chunk in response.aiter_bytes():
                        buffer.extend(chunk)
                        if len(buffer) > limit:
                            raise ImageFetchError("image is too large", 413)
                    if not buffer:
                        raise ImageFetchError("image response was empty", 502)
                    if not media_type.startswith("image/"):
                        sniffed = sniff_image_type(bytes(buffer))
                        if sniffed is None:
                            raise ImageFetchError("remote URL is not an image", 415)
                        media_type = sniffed
                    return bytes(buffer), media_type
            except httpx.TimeoutException as exc:
                raise ImageFetchError("image fetch timed out", 504) from exc
            except (httpx.HTTPError, httpx.InvalidURL) as exc:
                raise ImageFetchError("image fetch failed", 502) from exc
        raise ImageFetchError("too many image redirects", 502)


@router.get("/health")
async def health(pipeline: PipelineDep) -> dict[str, Any]:
    engines = _engines(pipeline)
    return {
        "status": "ok",
        "name": "PageGlyph",
        "version": __version__,
        **engines,
    }


@router.get("/models")
async def models(settings: SettingsDep, auth: AuthDep) -> dict[str, Any]:
    del auth
    return {
        "models": model_registry.registry(),
        "installed": {
            "ollama": model_registry.installed_ollama_models(),
            "mlx": model_registry.installed_mlx_models(settings),
        },
        "recommended": model_registry.recommendation(settings),
    }


@router.get("/config")
async def config(settings: SettingsDep, auth: AdminDep) -> dict[str, Any]:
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


@router.post("/fetch-image")
async def fetch_image(request: Request, settings: SettingsDep, auth: AuthDep) -> JSONResponse:
    """Fetch a page image server-side when the browser blocks cross-origin.

    The endpoint is deliberately narrow: HTTP(S) only, public addresses only
    (unless ``server.allow_private_image_fetch`` is set), image content types
    only, bounded size and redirects.  It never logs the URL.
    """
    del auth
    try:
        body = await request.json()
    except BodyTooLarge:
        raise
    except Exception:
        return _error("invalid JSON body")
    url = body.get("url")
    if not isinstance(url, str) or not url.strip():
        return _error("url is required")
    referer = body.get("referer") or ""
    if referer and (not isinstance(referer, str) or "\r" in referer or "\n" in referer):
        return _error("invalid referer")
    try:
        checked = await asyncio.to_thread(
            validate_image_url,
            url.strip(),
            allow_private=settings.server.allow_private_image_fetch,
        )
        payload, media_type = await _download_image(checked, settings, referer=referer)
    except ImageFetchError as exc:
        return _error(str(exc), exc.status, "image_fetch_error")
    encoded = base64.b64encode(payload).decode("ascii")
    return JSONResponse(
        {
            "ok": True,
            "mediaType": media_type,
            "bytes": len(payload),
            "dataUrl": f"data:{media_type};base64,{encoded}",
        }
    )


@router.post("/translate/text")
async def translate_text(request: Request, pipeline: PipelineDep, auth: AuthDep) -> JSONResponse:
    del auth
    try:
        body = await request.json()
    except BodyTooLarge:
        raise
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
        translations, translator, called = await run_cancellable(
            request,
            pipeline.translate_texts,
            texts,
            source_lang=source_lang,
            target_lang=target_lang,
            context=body.get("context") or "",
            use_cache=bool(body.get("cache", True)),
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
    context = ""
    if content_type.startswith("multipart/"):
        form = await request.form()
        upload = form.get("image") or form.get("file")
        if isinstance(upload, StarletteUploadFile):
            data = await upload.read()
        source_lang = str(form.get("sourceLang") or form.get("source_lang") or "auto")
        target_lang = str(form.get("targetLang") or form.get("target_lang") or "")
        without_image = str(form.get("withoutImage") or "").lower() == "true"
        output_format = str(form.get("format") or "") or None
        context = str(form.get("context") or "")
    else:
        try:
            body = await request.json()
        except BodyTooLarge:
            raise
        except Exception:
            return _error("invalid JSON body")
        data = body.get("image") or body.get("src")
        source_lang = str(body.get("sourceLang") or body.get("source_lang") or "auto")
        target_lang = str(body.get("targetLang") or body.get("target_lang") or "")
        without_image = bool(body.get("withoutImage", False))
        output_format = body.get("format")
        context = str(body.get("context") or "")
    if data is None:
        return _error("image is required")
    if output_format and str(output_format).lower() not in {"jpeg", "jpg", "png", "webp"}:
        return _error("unsupported output format", 400, "invalid_request_error")
    if _remote_path(data, request):
        return _error("file paths are disabled for remote clients", 403, "forbidden")
    try:
        result = await run_cancellable(
            request,
            pipeline.translate_image,
            data,
            source_lang=source_lang,
            target_lang=target_lang,
            without_image=without_image,
            output_format=output_format,
            context=context,
            progress=progress_callback(request),
            on_details=details_callback(request),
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
        timings=result.timings,
        pages=1,
        sourceLang=result.source_lang,
        targetLang=result.target_lang,
        preview=[group.text[:160] for group in result.groups[:8]],
        targets=[group.target[:160] for group in result.groups[:8] if group.target],
    )
    record_timings(request, result.timings)
    payload: dict[str, Any] = {
        "success": True,
        "width": result.width,
        "height": result.height,
        "sourceLang": result.source_lang,
        "targetLang": result.target_lang,
        "engine": result.engine,
        "model": result.model,
        "elapsedMs": result.elapsed_ms,
        "timings": result.timings,
        "imgMap": result.img_map(),
    }
    if result.image and not without_image:
        payload["image"] = base64.b64encode(result.image).decode("ascii")
        payload["mediaType"] = result.media_type
    return JSONResponse(payload)


@router.post("/diagnostics/image")
async def diagnostics_image(
    request: Request,
    pipeline: PipelineDep,
    settings: SettingsDep,
    auth: AdminDep,
) -> JSONResponse:
    """Inspect OCR, groups, translation and stage timings for one image.

    This is the "why did it translate like that?" endpoint.  It returns the
    individual OCR lines with confidence and geometry, the grouped translations,
    engine/model, cache state and stage timings.  ``annotate=true`` also returns
    a JPEG with boxes drawn on the original.
    """
    del auth
    content_type = request.headers.get("content-type", "")
    data: str | bytes | None = None
    source_lang = "auto"
    target_lang = ""
    do_translate = True
    do_annotate = False
    context = ""
    if content_type.startswith("multipart/"):
        form = await request.form()
        upload = form.get("image") or form.get("file")
        if isinstance(upload, StarletteUploadFile):
            data = await upload.read()
        source_lang = str(form.get("sourceLang") or form.get("source_lang") or "auto")
        target_lang = str(form.get("targetLang") or form.get("target_lang") or "")
        do_translate = str(form.get("translate") or "true").lower() != "false"
        do_annotate = str(form.get("annotate") or "false").lower() == "true"
        context = str(form.get("context") or "")
    else:
        try:
            body = await request.json()
        except BodyTooLarge:
            raise
        except Exception:
            return _error("invalid JSON body")
        data = body.get("image") or body.get("src")
        source_lang = str(body.get("sourceLang") or body.get("source_lang") or "auto")
        target_lang = str(body.get("targetLang") or body.get("target_lang") or "")
        do_translate = bool(body.get("translate", True))
        do_annotate = bool(body.get("annotate", False))
        context = str(body.get("context") or "")
    if data is None:
        return _error("image is required")
    if _remote_path(data, request):
        return _error("file paths are disabled for remote clients", 403, "forbidden")
    try:
        decoded = decode_image(data)
        if do_translate:
            result = await run_cancellable(
                request,
                pipeline.translate_image,
                decoded,
                source_lang=source_lang,
                target_lang=target_lang,
                without_image=True,
                context=context,
                progress=progress_callback(request),
                on_details=details_callback(request),
                no_cache=True,
                timeout=settings.server.request_timeout_s,
            )
            lines = result.lines
            groups = result.groups
            timings = result.timings
            engine = result.engine
            model = result.model
            target = result.target_lang
            cached = result.cached
        else:
            import time as _time

            started = _time.perf_counter()
            progress_callback(request)("ocr")
            ocr_result = await run_cancellable(
                request,
                pipeline.ocr_image,
                decoded,
                source_lang=source_lang,
                cache=False,
                timeout=settings.server.request_timeout_s,
            )
            groups, _stats = group_lines(ocr_result.lines)
            progress_callback(request)("group")
            lines = ocr_result.lines
            timings = {
                "ocr_ms": round(ocr_result.elapsed_ms, 1),
                "translate_ms": 0.0,
                "render_ms": 0.0,
                "total_ms": round((_time.perf_counter() - started) * 1000, 1),
            }
            engine = ""
            model = ""
            target = normalize(target_lang or pipeline.settings.translate.target_lang)
            cached = False
        annotated = annotate(decoded.image, lines, groups) if do_annotate else b""
    except ImageDecodeError as exc:
        return _error(str(exc))
    except (JobRejected, JobCancelled):
        raise
    except TimeoutError:
        return _error("diagnostics timed out", 504, "timeout")
    except Exception as exc:
        log.exception("diagnostics failed")
        return _error(str(exc), 500, "diagnostics_error")
    profile = analyze_image(decoded.image)
    extracted = extract_fields(lines)
    payload: dict[str, Any] = {
        "success": True,
        "width": decoded.width,
        "height": decoded.height,
        "imageProfile": profile.to_dict(),
        "classification": classify_image(profile, lines, extracted),
        "fields": extracted,
        "ocrDiagnostics": dict(getattr(pipeline.ocr, "last_diagnostics", {}) or {}),
        "sourceLang": normalize(source_lang),
        "targetLang": target,
        "engine": engine,
        "model": model,
        "cached": cached,
        "timings": timings,
        "ocr": [
            {
                "text": line.text,
                "confidence": round(line.score, 4),
                "geometry": line.rect.to_dict(),
                "polygon": line.polygon,
                "direction": line.direction,
            }
            for line in lines
        ],
        "groups": [group.to_dict() for group in groups],
    }
    if annotated:
        payload["annotated"] = base64.b64encode(annotated).decode("ascii")
        payload["annotatedMediaType"] = "image/jpeg"
    set_monitor_summary(
        request,
        boxes=len(groups),
        lines=len(lines),
        engine=engine,
        model=model,
        cached=cached,
        timings=timings,
        pages=0,
        diagnostic=True,
    )
    record_timings(request, timings)
    return JSONResponse(payload)


@router.post("/ocr")
async def ocr(
    request: Request,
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
        output, pages = await run_cancellable(
            request,
            translate_pdf,
            data,
            pipeline,
            settings,
            source_lang=source_lang,
            target_lang=target_lang,
            dpi=dpi,
            progress=lambda done, total: progress_callback(request)("pdf", done, total),
            on_details=details_callback(request),
            timeout=settings.server.request_timeout_s * 4,
        )
    except PdfError as exc:
        return _error(str(exc))
    except (JobRejected, JobCancelled, TranslationCancelled):
        raise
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


def _pdf_job_payload(job: Any) -> dict[str, Any]:
    url = f"/api/v1/translate/pdf/jobs/{job.id}/result" if job.status == "completed" else ""
    return job.to_dict(result_url=url)


@router.post("/translate/pdf/jobs", status_code=202)
async def pdf_job_create(
    request: Request,
    pipeline: PipelineDep,
    settings: SettingsDep,
    auth: JobAuthDep,
    file: UploadFile = File(...),
    source_lang: str = Form(default="auto", alias="sourceLang"),
    target_lang: str = Form(default="", alias="targetLang"),
    dpi: int | None = Form(default=None),
) -> JSONResponse:
    del auth
    data = await file.read()
    if not data.startswith(b"%PDF"):
        return _error("not a PDF file")
    if len(data) > settings.server.max_upload_mb * 1024 * 1024:
        return _error("PDF is too large", 413)
    job = await asyncio.to_thread(
        request.app.state.pdf_jobs.create,
        data,
        pipeline,
        settings,
        source_lang=source_lang,
        target_lang=target_lang,
        dpi=dpi,
        source_name=file.filename or "",
    )
    return JSONResponse(_pdf_job_payload(job), status_code=202)


@router.get("/translate/pdf/jobs")
async def pdf_job_list(request: Request, auth: JobAuthDep) -> dict[str, Any]:
    del auth
    return {"jobs": [_pdf_job_payload(job) for job in request.app.state.pdf_jobs.list()]}


@router.get("/translate/pdf/jobs/{job_id}")
async def pdf_job_status(request: Request, job_id: str, auth: JobAuthDep) -> JSONResponse:
    del auth
    job = request.app.state.pdf_jobs.get(job_id)
    if job is None:
        return _error("job not found", 404, "not_found")
    return JSONResponse(_pdf_job_payload(job))


@router.get("/translate/pdf/jobs/{job_id}/result")
async def pdf_job_result(request: Request, job_id: str, auth: JobAuthDep) -> Response:
    del auth
    data = request.app.state.pdf_jobs.read_result(job_id)
    if data is None:
        job = request.app.state.pdf_jobs.get(job_id)
        if job is None:
            return _error("job not found", 404, "not_found")
        return _error(f"job is {job.status}", 409, "not_ready")
    return Response(
        content=data,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="pageglyph-{job_id}.pdf"'},
    )


@router.delete("/translate/pdf/jobs/{job_id}")
async def pdf_job_cancel(request: Request, job_id: str, auth: JobAuthDep) -> JSONResponse:
    del auth
    store = request.app.state.pdf_jobs
    job = store.get(job_id)
    if job is None:
        return _error("job not found", 404, "not_found")
    if job.status in TERMINAL:
        store.remove(job_id)
        return JSONResponse({"id": job_id, "deleted": True})
    job = store.cancel(job_id)
    return JSONResponse(_pdf_job_payload(job))


@router.post("/translate/pdf/jobs/{job_id}/resume", status_code=202)
async def pdf_job_resume(
    request: Request,
    job_id: str,
    pipeline: PipelineDep,
    settings: SettingsDep,
    auth: JobAuthDep,
) -> JSONResponse:
    del auth
    store = request.app.state.pdf_jobs
    job = store.get(job_id)
    if job is None:
        return _error("job not found", 404, "not_found")
    if job.status not in {"failed", "cancelled"}:
        return _error(
            f"job is {job.status}; only failed or cancelled jobs can resume", 409, "not_resumable"
        )
    resumed = await asyncio.to_thread(store.resume, job_id, pipeline, settings)
    return JSONResponse(_pdf_job_payload(resumed), status_code=202)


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
                result = await run_cancellable(
                    request,
                    pipeline.translate_image,
                    raw,
                    source_lang=source_lang,
                    target_lang=target_lang,
                    timeout=settings.server.request_timeout_s,
                )
            except (JobRejected, JobCancelled):
                raise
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
    set_monitor_summary(
        request,
        pages=sum(1 for item in summary if item.get("success")),
        files=len(files),
    )
    return Response(
        content=archive.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="pageglyph-batch.zip"'},
    )


@router.get("/status")
async def status(request: Request, pipeline: PipelineDep, auth: AdminDep) -> JSONResponse:
    del auth
    monitor = request.app.state.monitor
    data = monitor.snapshot()
    try:
        persisted = pipeline.cache.page_stats()
    except Exception:
        persisted = {}
    data.update(
        {
            "status": "ok",
            "version": __version__,
            **_engines(pipeline),
            "cache": pipeline.cache.stats(),
            "jobs": pipeline.scheduler.snapshot(),
        }
    )
    if persisted.get("samples"):
        data["pageStats"] = persisted
    return JSONResponse(data)


@router.get("/cache/stats")
async def cache_stats(pipeline: PipelineDep, auth: AdminDep) -> dict[str, Any]:
    del auth
    return pipeline.cache.stats()


@router.post("/cache/clear")
async def cache_clear(pipeline: PipelineDep, auth: AdminDep) -> dict[str, Any]:
    del auth
    pipeline.cache.clear()
    return {"success": True, "stats": pipeline.cache.stats()}


# -- Archive (CBZ/ZIP) batch translation jobs ----------------------------


def _archive_job_payload(job: Any) -> dict[str, Any]:
    result_url = (
        f"/api/v1/translate/archive/jobs/{job.id}/result"
        if job.status in {"completed", "partial"} and job.has_result
        else ""
    )
    pages_url = (
        f"/api/v1/translate/archive/jobs/{job.id}/pages"
        if job.status in {"completed", "partial"} and getattr(job, "has_pages", False)
        else ""
    )
    return job.to_dict(result_url=result_url, pages_url=pages_url)


@router.post("/translate/archive/jobs", status_code=202)
async def archive_job_create(
    request: Request,
    pipeline: PipelineDep,
    settings: SettingsDep,
    auth: JobAuthDep,
    file: UploadFile = File(...),
    source_lang: str = Form(default="auto", alias="sourceLang"),
    target_lang: str = Form(default="", alias="targetLang"),
    series_id: str = Form(default="", alias="seriesId"),
) -> JSONResponse:
    del auth
    data = await file.read()
    if len(data) > settings.server.max_upload_mb * 1024 * 1024:
        return _error("archive is too large", 413)
    # Basic validation: must be a valid ZIP/CBZ.
    import io as _io
    import zipfile as _zf

    try:
        with _zf.ZipFile(_io.BytesIO(data)) as zf:
            if not any(
                Path(n).suffix.lower()
                in {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".avif", ".tiff", ".tif"}
                for n in zf.namelist()
                if not n.startswith("__MACOSX/") and not n.endswith("/")
            ):
                return _error("no supported images found in archive")
    except _zf.BadZipFile:
        return _error("not a valid ZIP/CBZ archive")
    from pageglyph.archive.jobs import ArchiveJobStore

    store: ArchiveJobStore = request.app.state.archive_jobs
    job = await asyncio.to_thread(
        store.create,
        data,
        pipeline,
        settings,
        source_lang=source_lang,
        target_lang=target_lang,
        series_id=series_id,
        source_name=file.filename or "",
    )
    return JSONResponse(_archive_job_payload(job), status_code=202)


@router.get("/translate/archive/jobs")
async def archive_job_list(request: Request, auth: JobAuthDep) -> dict[str, Any]:
    del auth
    return {"jobs": [_archive_job_payload(j) for j in request.app.state.archive_jobs.list()]}


@router.get("/translate/archive/jobs/{job_id}")
async def archive_job_status(request: Request, job_id: str, auth: JobAuthDep) -> JSONResponse:
    del auth
    job = request.app.state.archive_jobs.get(job_id)
    if job is None:
        return _error("job not found", 404, "not_found")
    return JSONResponse(_archive_job_payload(job))


@router.get("/translate/archive/jobs/{job_id}/result")
async def archive_job_result(request: Request, job_id: str, auth: JobAuthDep) -> Response:
    del auth
    data = request.app.state.archive_jobs.read_result(job_id)
    if data is None:
        job = request.app.state.archive_jobs.get(job_id)
        if job is None:
            return _error("job not found", 404, "not_found")
        return _error(f"job is {job.status}", 409, "not_ready")
    return Response(
        content=data,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="pageglyph-archive-{job_id}.zip"'},
    )


@router.delete("/translate/archive/jobs/{job_id}")
async def archive_job_cancel(request: Request, job_id: str, auth: JobAuthDep) -> JSONResponse:
    del auth
    store = request.app.state.archive_jobs
    job = store.get(job_id)
    if job is None:
        return _error("job not found", 404, "not_found")
    if job.status in TERMINAL:
        store.remove(job_id)
        return JSONResponse({"id": job_id, "deleted": True})
    job = store.cancel(job_id)
    return JSONResponse(_archive_job_payload(job))


@router.post("/translate/archive/jobs/{job_id}/resume", status_code=202)
async def archive_job_resume(
    request: Request,
    job_id: str,
    pipeline: PipelineDep,
    settings: SettingsDep,
    auth: JobAuthDep,
) -> JSONResponse:
    del auth
    store = request.app.state.archive_jobs
    job = store.get(job_id)
    if job is None:
        return _error("job not found", 404, "not_found")
    if job.status not in {"failed", "cancelled"}:
        return _error(
            f"job is {job.status}; only failed or cancelled jobs can resume",
            409,
            "not_resumable",
        )
    resumed = await asyncio.to_thread(store.resume, job_id, pipeline, settings)
    return JSONResponse(_archive_job_payload(resumed), status_code=202)


@router.get("/translate/archive/jobs/{job_id}/pages")
async def archive_job_pages(request: Request, job_id: str, auth: JobAuthDep) -> JSONResponse:
    """Return per-page metadata and image URLs for the side-by-side viewer."""
    del auth
    store = request.app.state.archive_jobs
    pages = await asyncio.to_thread(store.list_pages, job_id)
    if pages is None:
        job = store.get(job_id)
        if job is None:
            return _error("job not found", 404, "not_found")
        return _error(f"job is {job.status}; pages not available", 409, "not_ready")
    return JSONResponse({"pages": pages})


@router.get("/translate/archive/jobs/{job_id}/pages/{page_index}/{side}")
async def archive_job_page_image(
    request: Request, job_id: str, page_index: int, side: str, auth: JobAuthDep
) -> Response:
    """Serve a single original or translated page image."""
    del auth
    if side not in {"original", "translated"}:
        return _error("side must be 'original' or 'translated'", 400, "invalid_side")
    store = request.app.state.archive_jobs
    result = await asyncio.to_thread(store.read_page, job_id, page_index, side)
    if result is None:
        job = store.get(job_id)
        if job is None:
            return _error("job not found", 404, "not_found")
        return _error("page image not available", 404, "not_found")
    image_bytes, media_type = result
    return Response(content=image_bytes, media_type=media_type)
