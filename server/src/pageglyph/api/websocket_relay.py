"""ImageTrans Desktop WebSocket relay.

Implements the B4J RunFunction protocol so the official ImageTrans desktop
client can register itself and relay Translate / TranslateRegion calls through
PageGlyph.  Written from the public protocol description and observed message
shapes only — no GPL code from the ImageTrans extension is copied.

Protocol overview
-----------------
1. Client connects to ``ws://host:port/ws``.
2. Client sends ``{"function": "set_name_and_password", "params": [name, password]}``.
   Server validates credentials and registers the instance in ``/list``.
3. Client may send ``{"function": "Translate", "params": [...]}`` or
   ``{"function": "TranslateRegion", "params": [...]}``.  The server runs the
   corresponding pipeline call and replies with
   ``{"success": true, "result": <response body>}``.
4. Either side may close the connection at any time; the instance is removed
   from ``/list`` when the socket goes away.

All messages are JSON text frames.  Errors are returned as
``{"success": false, "message": "..."}`` so the desktop client can display them.

Authentication and file-path rules are shared with the HTTP compatibility
endpoints: a WebSocket must not be a way around the token requirement or the
remote-client path restriction.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import threading
import time
from dataclasses import dataclass
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from starlette.websockets import WebSocketState

from pageglyph.api.imagetrans import _authorized, _path_allowed
from pageglyph.config import Settings
from pageglyph.core.jobs import JobCancelled, JobRejected
from pageglyph.core.pipeline import Pipeline, result_to_imagetrans
from pageglyph.image.io import ImageDecodeError
from pageglyph.translate.base import TranslationCancelled, TranslationError

log = logging.getLogger(__name__)

router = APIRouter(tags=["imagetrans-ws"])

#: Largest accepted text frame.  A base64 image plus JSON overhead must fit
#: inside the same upload budget the HTTP endpoints enforce.
MAX_FRAME_BYTES = 64 * 1024 * 1024


@dataclass
class DesktopInstance:
    """A registered desktop client, listed by ``GET /list`` while connected."""

    name: str
    display_name: str
    busy: bool = False


class DesktopRegistry:
    """Connection-scoped instances.

    Registration lives exactly as long as the socket: there is no background
    reaper and no stale entry after a crash, because the handler unregisters in
    its ``finally`` block.
    """

    def __init__(self) -> None:
        self._instances: dict[int, DesktopInstance] = {}

    def register(self, key: int, name: str, display_name: str) -> DesktopInstance:
        instance = DesktopInstance(name=name, display_name=display_name)
        self._instances[key] = instance
        return instance

    def unregister(self, key: int) -> None:
        self._instances.pop(key, None)

    def set_busy(self, key: int, busy: bool) -> None:
        instance = self._instances.get(key)
        if instance is not None:
            instance.busy = busy

    def snapshot(self) -> list[dict[str, Any]]:
        return [
            {
                "name": item.name,
                "displayName": item.display_name,
                "running": item.busy,
            }
            for item in self._instances.values()
        ]


def get_registry(ws: WebSocket) -> DesktopRegistry:
    registry = getattr(ws.app.state, "desktop_instances", None)
    if registry is None:
        registry = DesktopRegistry()
        ws.app.state.desktop_instances = registry
    return registry


async def _run_pipeline(
    fn: Any,
    *args: Any,
    timeout: float,
    **kwargs: Any,
) -> Any:
    """Run a blocking pipeline call off the event loop, with a deadline.

    Mirrors ``run_cancellable`` for sockets: the worker thread observes a shared
    event between stages, and a late result is consumed so a timed-out job does
    not log an unhandled exception.
    """
    cancel_event = threading.Event()
    task = asyncio.create_task(fn_async(fn, args, kwargs, cancel_event))
    deadline = time.monotonic() + max(0.1, timeout)
    try:
        while True:
            done, _ = await asyncio.wait({task}, timeout=0.25)
            if task in done:
                return task.result()
            if time.monotonic() >= deadline:
                cancel_event.set()
                _discard(task)
                raise TimeoutError("job timed out")
    except asyncio.CancelledError:
        cancel_event.set()
        _discard(task)
        raise


async def fn_async(fn: Any, args: tuple, kwargs: dict, cancel_event: threading.Event) -> Any:
    return await asyncio.to_thread(fn, *args, cancel_event=cancel_event, **kwargs)


def _discard(task: asyncio.Task[Any]) -> None:
    def _consume(done: asyncio.Task[Any]) -> None:
        with contextlib.suppress(BaseException):
            done.result()

    task.add_done_callback(_consume)


def _source_allowed(src: str, ws: WebSocket, settings: Settings) -> bool:
    """Apply the HTTP file-path rule to a socket client.

    ``_path_allowed`` reads ``request.client``; a WebSocket exposes the same
    attribute, so the check is reused rather than reimplemented.
    """
    return _path_allowed(src, ws, settings)  # type: ignore[arg-type]


async def _handle_translate(
    pipeline: Pipeline,
    settings: Settings,
    params: list[Any],
    ws: WebSocket,
) -> dict[str, Any]:
    """Run a full-image translation from WebSocket parameters.

    The B4J protocol passes positional arguments; observed order is
    ``[base64, sourceLang, targetLang]`` with optional trailing fields.
    """
    if not params:
        return {"success": False, "message": "missing translate parameters"}
    src = str(params[0]) if params[0] else ""
    if not src:
        return {"success": False, "message": "missing image data"}
    if not _source_allowed(src, ws, settings):
        return {"success": False, "message": "file paths are disabled for remote clients"}
    source_lang = (
        str(params[1]) if len(params) > 1 and params[1] else settings.translate.source_lang
    )
    target_lang = (
        str(params[2]) if len(params) > 2 and params[2] else settings.translate.target_lang
    )

    try:
        result = await _run_pipeline(
            pipeline.translate_image,
            src,
            source_lang=source_lang,
            target_lang=target_lang,
            without_image=False,
            timeout=settings.server.request_timeout_s,
        )
    except TimeoutError:
        return {"success": False, "message": "timeout"}
    except (JobRejected, JobCancelled, TranslationCancelled) as exc:
        return {"success": False, "message": str(exc)}
    except (ImageDecodeError, TranslationError, RuntimeError, ValueError) as exc:
        log.warning("ws translate failed: %s", exc)
        return {"success": False, "message": str(exc)}
    except Exception as exc:
        log.exception("unexpected ws translate failure")
        return {"success": False, "message": f"internal error: {exc}"}

    payload = result_to_imagetrans(result, include_image=True)
    payload.update(
        {
            "engine": result.engine,
            "model": result.model,
            "elapsedMs": result.elapsed_ms,
            "sourceLang": result.source_lang,
            "targetLang": result.target_lang,
        }
    )
    return {"success": True, "result": payload}


async def _handle_translate_region(
    pipeline: Pipeline,
    settings: Settings,
    params: list[Any],
    ws: WebSocket,
) -> dict[str, Any]:
    """Run a region translation from WebSocket parameters."""
    if not params:
        return {"success": False, "message": "missing translateRegion parameters"}
    data = str(params[0]) if params[0] else ""
    if not data:
        return {"success": False, "message": "missing base64 data"}
    if not _source_allowed(data, ws, settings):
        return {"success": False, "message": "file paths are disabled for remote clients"}
    source_lang = (
        str(params[1]) if len(params) > 1 and params[1] else settings.translate.source_lang
    )
    target_lang = (
        str(params[2]) if len(params) > 2 and params[2] else settings.translate.target_lang
    )

    try:
        region = await _run_pipeline(
            pipeline.translate_region,
            data,
            source_lang=source_lang,
            target_lang=target_lang,
            timeout=settings.server.request_timeout_s,
        )
    except TimeoutError:
        return {"success": False, "message": "timeout"}
    except (JobRejected, JobCancelled, TranslationCancelled) as exc:
        return {"success": False, "message": str(exc)}
    except (ImageDecodeError, TranslationError, RuntimeError, ValueError) as exc:
        return {"success": False, "message": str(exc)}
    except Exception as exc:
        log.exception("unexpected ws translateRegion failure")
        return {"success": False, "message": f"internal error: {exc}"}

    return {"success": True, "result": {"success": True, "regionMap": region}}


@router.websocket("/ws")
async def websocket_relay(ws: WebSocket) -> None:
    """Accept ImageTrans desktop clients over WebSocket."""
    settings: Settings = ws.app.state.settings
    pipeline: Pipeline = ws.app.state.pipeline
    registry = get_registry(ws)
    key = id(ws)
    registered_name: str | None = None

    # A public server requires the token even from a loopback-looking peer, so
    # the handshake carries the same credential the HTTP form does.
    handshake_params = {
        "password": ws.query_params.get("password", ""),
    }
    if not _authorized(ws, handshake_params, settings):  # type: ignore[arg-type]
        await ws.close(code=4001)
        return

    await ws.accept()
    try:
        while True:
            raw = await ws.receive_text()
            if len(raw) > MAX_FRAME_BYTES:
                await ws.send_json({"success": False, "message": "request body is too large"})
                await ws.close(code=1009)
                return
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                await ws.send_json({"success": False, "message": "invalid JSON"})
                continue
            if not isinstance(msg, dict):
                await ws.send_json({"success": False, "message": "expected a JSON object"})
                continue

            function = msg.get("function", "")
            params = msg.get("params", [])
            if not isinstance(params, list):
                params = [params]

            if function == "set_name_and_password":
                name = str(params[0]) if params else ""
                password = str(params[1]) if len(params) > 1 else ""
                if not _authorized(ws, {"password": password}, settings):  # type: ignore[arg-type]
                    await ws.send_json({"success": False, "message": "unauthorized"})
                    await ws.close(code=4001)
                    return
                registered_name = name or "desktop"
                display_name = str(params[2]) if len(params) > 2 and params[2] else registered_name
                registry.register(key, registered_name, display_name)
                log.info("WebSocket client registered: %s", registered_name)
                await ws.send_json({"success": True, "message": "registered"})
                continue

            # All other functions require prior registration.
            if registered_name is None:
                await ws.send_json(
                    {"success": False, "message": "call set_name_and_password first"}
                )
                continue

            registry.set_busy(key, True)
            try:
                if function == "Translate":
                    response = await _handle_translate(pipeline, settings, params, ws)
                elif function == "TranslateRegion":
                    response = await _handle_translate_region(pipeline, settings, params, ws)
                else:
                    response = {"success": False, "message": f"unknown function: {function}"}
            finally:
                registry.set_busy(key, False)

            await ws.send_json(response)

    except WebSocketDisconnect:
        log.debug("WebSocket client disconnected: %s", registered_name or "<unregistered>")
    except Exception:
        log.exception("WebSocket relay error for %s", registered_name or "<unregistered>")
        if ws.client_state == WebSocketState.CONNECTED:
            await ws.close(code=1011)
    finally:
        registry.unregister(key)
