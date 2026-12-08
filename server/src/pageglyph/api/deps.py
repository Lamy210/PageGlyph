"""FastAPI dependencies and authentication."""

from __future__ import annotations

import secrets
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status

from pageglyph.config import Settings
from pageglyph.core.pipeline import Pipeline


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_pipeline(request: Request) -> Pipeline:
    return request.app.state.pipeline


def _check_token(request: Request, *, allow_cookie: bool = False) -> None:
    """Validate the optional API token.

    Loopback requests are always allowed so ImageTrans desktop and the official
    browser extension keep working without configuration.  When the server is
    bound publicly, a token is mandatory (enforced at startup) and non-loopback
    requests must present it.  The web proxy may also use an HttpOnly cookie set
    by ``POST /web/session`` because a sandboxed iframe cannot send headers.
    """
    settings: Settings = request.app.state.settings
    token = settings.server.api_token
    if token is None or not token.get_secret_value():
        if settings.server.public:
            raise HTTPException(status_code=500, detail="public server requires an API token")
        return
    client_host = request.client.host if request.client else ""
    if client_host in {"127.0.0.1", "::1", "localhost", "testclient"}:
        return
    supplied = ""
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        supplied = auth[7:].strip()
    if not supplied:
        supplied = request.headers.get("x-pageglyph-token", "").strip()
    if not supplied and allow_cookie:
        supplied = request.cookies.get("pageglyph_web", "")
    if not supplied or not secrets.compare_digest(supplied, token.get_secret_value()):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="missing or invalid API token",
            headers={"WWW-Authenticate": "Bearer"},
        )


def require_token(request: Request) -> None:
    _check_token(request)


def require_web_token(request: Request) -> None:
    _check_token(request, allow_cookie=True)


SettingsDep = Annotated[Settings, Depends(get_settings)]
PipelineDep = Annotated[Pipeline, Depends(get_pipeline)]
AuthDep = Annotated[None, Depends(require_token)]
WebAuthDep = Annotated[None, Depends(require_web_token)]


def progress_callback(request: Request):
    """Return a stage callback bound to the current request's monitor entry."""
    monitor = request.app.state.monitor
    request_id = getattr(request.state, "monitor_id", None)

    def update(stage: str, done: int = 0, total: int = 1) -> None:
        monitor.progress(request_id, stage, done=done, total=total)

    return update


def set_monitor_summary(request: Request, **summary) -> None:
    request.state.monitor_summary = summary


def record_timings(request: Request, timings: dict[str, float]) -> None:
    """Record pipeline stage timings in the local Prometheus metrics."""
    metrics = request.app.state.metrics
    for key, metric in (
        ("ocr_ms", "ocr_duration"),
        ("translate_ms", "translate_duration"),
        ("render_ms", "render_duration"),
    ):
        value = timings.get(key)
        if value:
            metrics.observe(metric, float(value) / 1000.0)


def details_callback(request: Request):
    """Bind a metadata callback (page size, preview text) to the monitor entry."""
    monitor = request.app.state.monitor
    request_id = getattr(request.state, "monitor_id", None)

    def update(fields: dict | None = None, **extra) -> None:
        payload = dict(fields or {})
        payload.update(extra)
        monitor.update(request_id, **payload)

    return update
