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


def require_token(request: Request) -> None:
    """Validate the optional API token.

    Loopback requests are always allowed so ImageTrans desktop and the official
    browser extension keep working without configuration.  When the server is
    bound publicly, a token is mandatory (enforced at startup) and non-loopback
    requests must present it.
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
    if not supplied or not secrets.compare_digest(supplied, token.get_secret_value()):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="missing or invalid API token",
            headers={"WWW-Authenticate": "Bearer"},
        )


SettingsDep = Annotated[Settings, Depends(get_settings)]
PipelineDep = Annotated[Pipeline, Depends(get_pipeline)]
AuthDep = Annotated[None, Depends(require_token)]
