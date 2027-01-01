"""FastAPI application factory."""

from __future__ import annotations

import logging
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from starlette.types import ASGIApp, Receive, Scope, Send

from pageglyph import __version__
from pageglyph.api import imagetrans, manga, openai, rest, web, websocket_relay
from pageglyph.api.deps import BodyTooLarge
from pageglyph.api.desktop_relay import DesktopRelayHub
from pageglyph.archive.jobs import ArchiveJobStore
from pageglyph.config import Settings, load_settings
from pageglyph.core.jobs import JobCancelled, JobRejected
from pageglyph.core.metrics import Metrics
from pageglyph.core.monitor import Monitor
from pageglyph.core.pipeline import Pipeline
from pageglyph.pdf.jobs import PdfJobStore
from pageglyph.translate.base import TranslationCancelled

log = logging.getLogger(__name__)

PACKAGE_DIR = Path(__file__).resolve().parent
WEB_DIR = PACKAGE_DIR / "web"


class BodySizeLimitMiddleware:
    """Reject oversized request bodies before a route reads them.

    Content-Length is checked first; a streaming/chunked body is counted as it
    arrives, so a client cannot bypass the limit by omitting the header.  The
    limit allows a small multipart overhead on top of ``server.max_upload_mb``.
    Routes that parse JSON re-raise ``BodyTooLarge`` so the 413 here wins over
    their generic invalid-body handling.
    """

    def __init__(self, app: ASGIApp, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max(1, max_bytes)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = {key.decode("latin-1").lower(): value for key, value in scope.get("headers", [])}
        declared = headers.get("content-length", b"")
        if declared.isdigit() and (len(declared) > 15 or int(declared) > self.max_bytes):
            await self._reject(send)
            return
        received = 0
        started = False

        async def limited_receive() -> dict:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    raise BodyTooLarge
            return message

        async def tracking_send(message: dict) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, tracking_send)
        except BodyTooLarge:
            if not started:
                await self._reject(send)

    async def _reject(self, send: Send) -> None:
        body = b'{"error":{"message":"request body is too large","type":"too_large"}}'
        await send(
            {
                "type": "http.response.start",
                "status": 413,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode("ascii")),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})


def create_app(settings: Settings | None = None, pipeline: Pipeline | None = None) -> FastAPI:
    settings = settings or load_settings()
    loopback_hosts = {"127.0.0.1", "::1", "localhost"}
    token_missing = (
        settings.server.api_token is None or not settings.server.api_token.get_secret_value()
    )
    if settings.server.public and token_missing:
        raise RuntimeError("server.public=true requires server.api_token")
    if settings.server.host not in loopback_hosts and token_missing:
        raise RuntimeError(
            "binding to a non-loopback address requires server.api_token "
            "(set PAGEGLYPH_SERVER__API_TOKEN)"
        )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.settings = settings
        app.state.pipeline = pipeline or Pipeline(settings)
        app.state.metrics = Metrics()
        app.state.pipeline.set_metrics(app.state.metrics)
        app.state.monitor = Monitor(store_previews=settings.server.status_preview)
        if getattr(app.state, "desktop_relay", None) is None:
            app.state.desktop_relay = DesktopRelayHub()
        app.state.pdf_jobs = PdfJobStore(settings)
        app.state.archive_jobs = ArchiveJobStore(settings)
        log.info(
            "PageGlyph %s listening on %s:%s (ocr=%s, translate=%s)",
            __version__,
            settings.server.host,
            settings.server.port,
            settings.ocr.provider,
            settings.translate.provider,
        )
        try:
            yield
        finally:
            app.state.archive_jobs.shutdown()
            app.state.pdf_jobs.shutdown()
            app.state.pipeline.close()

    app = FastAPI(
        title="PageGlyph",
        version=__version__,
        description=(
            "Local-first translation for web pages, images, canvas, SVG and scanned PDFs. "
            "Includes an ImageTrans-compatible API."
        ),
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.metrics = Metrics()
    app.state.monitor = Monitor(store_previews=settings.server.status_preview)
    app.state.desktop_relay = DesktopRelayHub()

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.server.cors_origins or ["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-PageGlyph-Pages", "X-PageGlyph-Boxes", "X-PageGlyph"],
    )
    app.add_middleware(
        BodySizeLimitMiddleware,
        max_bytes=(max(1, settings.server.max_upload_mb) + 2) * 1024 * 1024,
    )

    @app.exception_handler(JobRejected)
    async def _job_rejected(request: Request, exc: JobRejected) -> JSONResponse:
        return JSONResponse(
            {
                "error": {
                    "message": str(exc),
                    "type": "busy",
                    "stage": exc.stage,
                    "reason": exc.reason,
                }
            },
            status_code=exc.status,
            headers={"Retry-After": str(max(1, round(exc.retry_after)))},
        )

    @app.exception_handler(JobCancelled)
    @app.exception_handler(TranslationCancelled)
    async def _job_cancelled(request: Request, exc: Exception) -> JSONResponse:
        return JSONResponse(
            {"error": {"message": str(exc), "type": "cancelled"}},
            status_code=499,
        )

    @app.middleware("http")
    async def observe(request: Request, call_next):
        started = time.perf_counter()
        path = request.url.path
        tracked = path in {
            "/translate",
            "/translateRegion",
            "/v1/chat/completions",
            "/v1/ocr",
        } or path.startswith("/api/v1/translate/")
        monitor: Monitor = request.app.state.monitor
        request_id = monitor.begin(path) if tracked else None
        request.state.monitor_id = request_id
        try:
            response = await call_next(request)
        except BaseException:
            # Client disconnect/cancellation must not leave a permanent
            # ``active`` entry in the status dashboard.
            monitor.finish(request_id, success=False, stage="cancelled")
            raise
        elapsed = time.perf_counter() - started
        metrics: Metrics = request.app.state.metrics
        metrics.inc("requests_total")
        metrics.observe("request_duration", elapsed)
        if response.status_code >= 500:
            metrics.inc("requests_errors_total")
        summary = getattr(request.state, "monitor_summary", None) or {}
        monitor.finish(
            request_id,
            success=response.status_code < 400,
            stage="done",
            summary=summary,
        )
        pages = int(summary.get("pages") or 0)
        if pages > 0 and not summary.get("cached") and not summary.get("diagnostic"):
            try:
                request.app.state.pipeline.cache.record_page(
                    kind=path,
                    pages=pages,
                    seconds=elapsed,
                    engine=str(summary.get("engine") or ""),
                    model=str(summary.get("model") or ""),
                    success=response.status_code < 400,
                )
            except Exception:
                log.debug("page statistics write failed", exc_info=True)
        response.headers["X-PageGlyph-Version"] = __version__
        response.headers["Access-Control-Allow-Private-Network"] = "true"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    app.include_router(imagetrans.router)
    app.include_router(manga.router)
    app.include_router(openai.router)
    app.include_router(rest.router)
    app.include_router(web.router)
    app.include_router(websocket_relay.router)

    if WEB_DIR.is_dir():
        app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    async def index() -> str:
        return _index_html(settings)

    @app.get("/healthz", response_class=PlainTextResponse, include_in_schema=False)
    async def healthz() -> str:
        return "ok"

    @app.get("/status", response_class=HTMLResponse, include_in_schema=False)
    async def status_page() -> str:
        page = WEB_DIR / "status.html"
        return page.read_text(encoding="utf-8") if page.is_file() else "<h1>Status</h1>"

    @app.get("/metrics", response_class=PlainTextResponse, include_in_schema=False)
    async def metrics_endpoint(request: Request) -> str:
        metrics: Metrics = request.app.state.metrics
        return metrics.render() + request.app.state.pipeline.scheduler.prometheus()

    return app


def _index_html(settings: Settings) -> str:
    page = WEB_DIR / "index.html"
    if page.is_file():
        return page.read_text(encoding="utf-8")
    return (
        "<!doctype html><meta charset=utf-8><title>PageGlyph</title>"
        "<h1>PageGlyph</h1><p>Workbench files are missing from this installation.</p>"
    )


def run() -> None:
    import uvicorn

    settings = load_settings()
    uvicorn.run(
        "pageglyph.app:create_app",
        factory=True,
        host=settings.server.host,
        port=settings.server.port,
        log_level=settings.observability.log_level.lower(),
        access_log=settings.server.access_log,
        ssl_certfile=settings.server.tls_cert or None,
        ssl_keyfile=settings.server.tls_key or None,
    )


if __name__ == "__main__":  # pragma: no cover
    os.environ.setdefault("PAGEGLYPH_HOME", str(Path.home() / ".pageglyph"))
    run()
