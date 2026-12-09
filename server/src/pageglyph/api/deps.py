"""FastAPI dependencies and authentication."""

from __future__ import annotations

import secrets
from typing import Annotated
from urllib.parse import urlparse

from fastapi import Depends, HTTPException, Request, status

from pageglyph.config import Settings
from pageglyph.core.pipeline import Pipeline

_LOOPBACK_CLIENTS = {"127.0.0.1", "::1", "localhost", "testclient"}
_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


def _client_is_loopback(request: Request) -> bool:
    host = request.client.host if request.client else ""
    return host in _LOOPBACK_CLIENTS


def _split_host(value: str) -> str:
    """Hostname from a Host header or URL host, without port/brackets."""
    value = (value or "").strip()
    if not value:
        return ""
    try:
        parsed = urlparse(f"//{value}")
    except ValueError:
        return ""
    return (parsed.hostname or "").strip("[]").lower()


def _trusted_hosts(settings: Settings) -> set[str]:
    hosts = set(_LOOPBACK_HOSTS) | {"testclient", "testserver"}
    hosts.update(item.strip("[]").lower() for item in settings.server.allowed_hosts if item.strip())
    server_host = _split_host(settings.server.host)
    if server_host and server_host not in {"0.0.0.0", "::"}:
        hosts.add(server_host)
    return hosts


def _host_trusted(request: Request, settings: Settings) -> bool:
    host = _split_host(request.headers.get("host", ""))
    if not host:
        return False
    if settings.server.public:
        # Public deployments may sit behind a proxy with any Host; the token is
        # mandatory there.  Operators can narrow this with allowed_hosts.
        if settings.server.allowed_hosts:
            return host in _trusted_hosts(settings)
        return True
    return host in _trusted_hosts(settings)


def _origin_trusted(request: Request, settings: Settings) -> bool:
    """Reject cross-origin browser administration.

    A missing Origin is allowed for CLI clients and same-origin navigations.
    Cross-origin pages, sandboxed ``null`` origins and DNS-rebinding hosts are
    rejected.  Local processes are outside this browser boundary.
    """
    origin = request.headers.get("origin", "")
    if not origin:
        return True
    if origin == "null":
        return False
    try:
        parsed = urlparse(origin)
    except ValueError:
        return False
    if parsed.scheme not in {"http", "https", "chrome-extension"}:
        return False
    host = (parsed.hostname or "").strip("[]").lower()
    if host in _LOOPBACK_HOSTS:
        return True
    configured = {
        item.rstrip("/").lower() for item in settings.server.cors_origins if item and item != "*"
    }
    if origin.rstrip("/").lower() in configured:
        return True
    request_host = _split_host(request.headers.get("host", ""))
    return bool(host) and host == request_host


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_pipeline(request: Request) -> Pipeline:
    return request.app.state.pipeline


def _check_token(request: Request, *, allow_cookie: bool = False) -> None:
    """Validate the optional API token.

    Loopback requests are allowed without a token only when the server is not
    public.  A public server always requires the token, including requests that
    arrive through a same-host reverse proxy and therefore look like loopback.
    The web proxy may also use an HttpOnly cookie set by ``POST /web/session``
    because a sandboxed iframe cannot send headers.
    """
    settings: Settings = request.app.state.settings
    token = settings.server.api_token
    if token is None or not token.get_secret_value():
        if settings.server.public:
            raise HTTPException(status_code=500, detail="public server requires an API token")
        return
    if _client_is_loopback(request) and not settings.server.public:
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


def require_admin(request: Request) -> None:
    """Protect configuration, status, cache and diagnostics.

    Host and Origin are checked before the token so a DNS-rebinding page cannot
    reach administration even if the server is loopback-bound.  When the server
    is public, the token is required even for loopback-looking requests.
    """
    settings: Settings = request.app.state.settings
    if not _host_trusted(request, settings):
        raise HTTPException(status_code=403, detail="untrusted Host header")
    if not _origin_trusted(request, settings):
        raise HTTPException(status_code=403, detail="cross-origin administration is disabled")
    _check_token(request, allow_cookie=True)


SettingsDep = Annotated[Settings, Depends(get_settings)]
PipelineDep = Annotated[Pipeline, Depends(get_pipeline)]
AuthDep = Annotated[None, Depends(require_token)]
WebAuthDep = Annotated[None, Depends(require_web_token)]
AdminDep = Annotated[None, Depends(require_admin)]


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
