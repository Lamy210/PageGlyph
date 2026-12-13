"""ImageTrans-compatible HTTP endpoints.

Implemented from the public API description and observed client behaviour.  No
GPL code from the ImageTrans extension is copied.  The goal is drop-in
compatibility with the official Chrome/Firefox extension, ImageTrans Android
and simple curl/scripts.
"""

from __future__ import annotations

import base64
import contextlib
import json
import logging
import secrets
import tempfile
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from fastapi import APIRouter, Request, WebSocket
from fastapi.responses import (
    HTMLResponse,
    JSONResponse,
    PlainTextResponse,
    RedirectResponse,
    Response,
)
from starlette.datastructures import UploadFile as StarletteUploadFile
from starlette.websockets import WebSocketDisconnect

from pageglyph import __version__
from pageglyph.api.deps import (
    DesktopRelayDep,
    PipelineDep,
    SettingsDep,
    details_callback,
    get_desktop_relay,
    progress_callback,
    record_timings,
    run_cancellable,
    set_monitor_summary,
)
from pageglyph.api.desktop_relay import DesktopRelayHub
from pageglyph.core.jobs import JobCancelled, JobRejected
from pageglyph.core.pipeline import result_to_imagetrans
from pageglyph.image.io import ImageDecodeError
from pageglyph.translate.base import TranslationCancelled, TranslationError

log = logging.getLogger(__name__)

router = APIRouter(tags=["imagetrans"])

IMAGETRANS_API_VERSION = "2.2.0"

CORS_HEADERS = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "POST, GET, OPTIONS, HEAD, DELETE, PUT",
    "Access-Control-Allow-Headers": (
        "Access-Control-Allow-Headers, Origin, Accept, X-Requested-With, Content-Type, "
        "Access-Control-Request-Method, Access-Control-Request-Headers, Authorization, api_key"
    ),
    "Access-Control-Allow-Private-Network": "true",
}


def _truthy(value: str | None) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


def _loopback(request: Request) -> bool:
    host = request.client.host if request.client else ""
    return host in {"127.0.0.1", "::1", "localhost", "testclient"}


def _authorized(request: Request, params: dict[str, str], settings) -> bool:
    # A public server must require the token even through a loopback proxy.
    if _loopback(request) and not settings.server.public:
        return True
    token = settings.server.api_token
    if token is None:
        return not settings.server.public
    supplied = params.get("password") or ""
    auth = request.headers.get("authorization", "")
    if not supplied and auth.lower().startswith("bearer "):
        supplied = auth[7:].strip()
    if not supplied:
        supplied = request.headers.get("x-pageglyph-token", "")
    return bool(supplied) and secrets.compare_digest(supplied, token.get_secret_value())


def _path_allowed(src: str, request: Request, settings) -> bool:
    if src.startswith(("data:", "http://", "https://")):
        return True
    if settings.server.public:
        return False
    try:
        is_file = Path(src).is_file()
    except OSError:
        return True
    if not is_file:
        return True
    # Remote clients must not be able to read arbitrary server files.
    return _loopback(request)


async def _params(request: Request) -> dict[str, str]:
    form = await request.form()
    values = {
        key: str(value) for key, value in form.items() if not isinstance(value, StarletteUploadFile)
    }
    for key, value in request.query_params.items():
        values.setdefault(key, value)
    return values


def _with_cors(response: Response) -> Response:
    for key, value in CORS_HEADERS.items():
        response.headers[key] = value
    response.headers["X-PageGlyph"] = __version__
    return response


def _finalize_translate(
    payload: dict[str, Any],
    *,
    return_type: str,
    callback: str,
    image_bytes: bytes | None,
    media_type: str,
) -> Response:
    if return_type == "html":
        if not image_bytes:
            return _with_cors(PlainTextResponse("image output is disabled (withoutImage=true)"))
        encoded = base64.b64encode(image_bytes).decode("ascii")
        html = f'<img src="data:{media_type};base64,{encoded}" alt="result" />'
        return _with_cors(HTMLResponse(html))
    if callback:
        return _with_cors(
            Response(
                content=f"{callback}({json.dumps(payload, ensure_ascii=False)})",
                media_type="text/html",
            )
        )
    return _with_cors(JSONResponse(payload))


def _ws_param_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


def _result_success(params: dict[str, Any]) -> bool:
    if "success" in params:
        return _ws_param_bool(params["success"])
    return any(key in params for key in ("imgMap", "regionMap", "output"))


def _result_map(params: dict[str, Any], *keys: str) -> dict[str, Any]:
    for key in keys:
        value = params.get(key)
        if isinstance(value, dict):
            return value
        if isinstance(value, str) and value.strip():
            try:
                parsed = json.loads(value)
            except ValueError:
                continue
            if isinstance(parsed, dict):
                return parsed
    return {}


_MIME_BY_SUFFIX = {
    ".png": "image/png",
    ".webp": "image/webp",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".bmp": "image/bmp",
    ".gif": "image/gif",
    ".tif": "image/tiff",
    ".tiff": "image/tiff",
}
_SUFFIX_BY_MIME = {"image/png": ".png", "image/webp": ".webp", "image/jpeg": ".jpg"}

# Relay ``output`` files must never disclose server configuration or secrets,
# even when they live inside an otherwise allowed root.
_RELAY_OUTPUT_DENIED_NAMES = {"config.toml", "pageglyph.toml", "ws_secret", ".env"}
_RELAY_OUTPUT_DENIED_SUFFIXES = {".toml", ".db", ".sqlite", ".sqlite3", ".key", ".pem", ".env"}


def _relay_output_name_denied(resolved: Path) -> bool:
    name = resolved.name.lower()
    if name in _RELAY_OUTPUT_DENIED_NAMES or "ws_secret" in name:
        return True
    return any(
        suffix in _RELAY_OUTPUT_DENIED_SUFFIXES
        for suffix in (part.lower() for part in resolved.suffixes)
    )


def _materialize_image_arg(value: str, settings, stem: str) -> tuple[str, Path | None]:
    """Decode a data URI to a temp file for the desktop (it opens file paths)."""
    if not value.startswith("data:"):
        return value, None
    header, _, payload = value.partition(",")
    mime = header[5:].split(";")[0].strip().lower()
    try:
        raw = base64.b64decode(payload, validate=False)
    except ValueError:
        return value, None
    directory = Path(settings.home) / "relay-tmp"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{stem}-{secrets.token_hex(6)}{_SUFFIX_BY_MIME.get(mime, '.bin')}"
    path.write_bytes(raw)
    return str(path), path


def _read_relay_output(value: str, settings) -> tuple[bytes, str] | None:
    """Read a desktop ``output`` file, restricted to temp/home directories.

    The path comes from a WebSocket client; reading arbitrary paths would let
    a client disclose server files. Files outside the allowed roots are
    ignored (the result is returned without ``img``).

    The roots stay broad for compatibility: the desktop client chooses where
    it writes output (``relay-tmp`` only holds inputs we materialize for it),
    so narrowing to a dedicated directory would silently drop ``img`` for
    real clients. Instead only image suffixes are read, and sensitive names
    (``config.toml``, ``ws_secret``, ``*.db``/``*.sqlite3``, ...) are refused
    even inside an allowed root. Checks use the resolved path, so a symlink
    or ``..`` trick cannot smuggle a denied file past them.
    """
    if not value:
        return None
    try:
        resolved = Path(value).resolve()
        roots = [Path(settings.home).resolve(), Path(tempfile.gettempdir()).resolve()]
        if not any(resolved == root or root in resolved.parents for root in roots):
            return None
        suffix = resolved.suffix.lower()
        if suffix not in _MIME_BY_SUFFIX or _relay_output_name_denied(resolved):
            return None
        if not resolved.is_file():
            return None
        max_bytes = max(1, settings.server.max_upload_mb) * 1024 * 1024
        if resolved.stat().st_size > max_bytes:
            return None
        data = resolved.read_bytes()
        return data, _MIME_BY_SUFFIX[suffix]
    except OSError:
        return None


async def _relay_translate_response(
    request: Request,
    settings,
    params: dict[str, str],
    *,
    src: str,
    source_lang: str,
    target_lang: str,
    without_image: bool,
    return_type: str,
    callback: str,
) -> Response | None:
    """Dispatch to a registered desktop instance; ``None`` means use local."""
    hub = get_desktop_relay(request)
    reservation = hub.reserve(params.get("displayName") or "default", params.get("password") or "")
    if reservation is None:
        return None
    arg_src = src
    cleanup: Path | None = None
    if _truthy(params.get("saveToFile")) and src.startswith("data:"):
        arg_src, cleanup = _materialize_image_arg(src, settings, "translate")
    args = [
        arg_src,
        source_lang,
        target_lang,
        params.get("withoutImage", ""),
        params.get("workflow", ""),
        params.get("projectSettings", ""),
        params.get("apis", ""),
        params.get("template", ""),
    ]
    try:
        result = await hub.dispatch(
            reservation, "Translate", args, timeout=settings.server.request_timeout_s
        )
    finally:
        if cleanup is not None:
            with contextlib.suppress(OSError):
                cleanup.unlink(missing_ok=True)
    if result is None:
        log.warning("desktop relay unavailable for /translate; falling back to local pipeline")
        return None
    if not _result_success(result):
        message = str(result.get("message") or "desktop instance failed to translate")
        return _with_cors(JSONResponse({"success": False, "message": message}))
    payload: dict[str, Any] = {
        "success": True,
        "imgMap": _result_map(result, "imgMap", "imgMapString"),
    }
    image_bytes: bytes | None = None
    media_type = "image/jpeg"
    if not without_image:
        got = _read_relay_output(str(result.get("output") or ""), settings)
        if got is not None:
            image_bytes, media_type = got
            payload["img"] = base64.b64encode(image_bytes).decode("ascii")
    boxes = payload["imgMap"].get("boxes")
    set_monitor_summary(
        request,
        cached=False,
        engine="desktop-relay",
        boxes=len(boxes) if isinstance(boxes, list) else 0,
    )
    return _finalize_translate(
        payload,
        return_type=return_type,
        callback=callback,
        image_bytes=image_bytes,
        media_type=media_type,
    )


async def _relay_region_response(
    request: Request,
    settings,
    params: dict[str, str],
    *,
    data: str,
    source_lang: str,
    target_lang: str,
) -> Response | None:
    """Dispatch a region job to a desktop instance; ``None`` means use local."""
    hub = get_desktop_relay(request)
    reservation = hub.reserve(params.get("displayName") or "default", params.get("password") or "")
    if reservation is None:
        return None
    arg, cleanup = _materialize_image_arg(data, settings, "region")
    try:
        result = await hub.dispatch(
            reservation,
            "TranslateRegion",
            [arg, source_lang, target_lang],
            timeout=settings.server.request_timeout_s,
        )
    finally:
        if cleanup is not None:
            with contextlib.suppress(OSError):
                cleanup.unlink(missing_ok=True)
    if result is None:
        log.warning(
            "desktop relay unavailable for /translateRegion; falling back to local pipeline"
        )
        return None
    if not _result_success(result):
        message = str(result.get("message") or "desktop instance failed to translate")
        return _with_cors(JSONResponse({"success": False, "message": message}))
    region = _result_map(result, "regionMap", "regionMapString")
    set_monitor_summary(request, cached=False, engine="desktop-relay")
    return _with_cors(JSONResponse({"success": True, "regionMap": region}))


@router.options("/{path:path}")
async def imagemtrans_options(path: str) -> Response:
    return _with_cors(Response(status_code=204))


@router.post("/translate")
async def translate(request: Request, pipeline: PipelineDep, settings: SettingsDep) -> Response:
    params = await _params(request)
    if not _authorized(request, params, settings):
        return _with_cors(
            JSONResponse({"success": False, "message": "unauthorized"}, status_code=401)
        )
    src = params.get("src", "")
    if not src:
        return _with_cors(PlainTextResponse("missing src"))
    if not _path_allowed(src, request, settings):
        return _with_cors(
            JSONResponse(
                {"success": False, "message": "file paths are disabled for remote clients"}
            )
        )
    source_lang = params.get("sourceLang") or settings.translate.source_lang
    target_lang = params.get("targetLang") or settings.translate.target_lang
    without_image = _truthy(params.get("withoutImage"))
    apis = params.get("apis") or ""
    template = params.get("template") or ""
    output_format = params.get("format") or None
    if output_format not in {None, "jpeg", "jpg", "png", "webp"}:
        output_format = None
    callback = params.get("callback") or ""
    return_type = (params.get("type") or "").lower()

    relayed = await _relay_translate_response(
        request,
        settings,
        params,
        src=src,
        source_lang=source_lang,
        target_lang=target_lang,
        without_image=without_image,
        return_type=return_type,
        callback=callback,
    )
    if relayed is not None:
        return relayed

    translator = pipeline.translator_for_request(apis) if apis else None
    try:
        result = await run_cancellable(
            request,
            pipeline.translate_image,
            src,
            source_lang=source_lang,
            target_lang=target_lang,
            without_image=without_image,
            translator=translator,
            template=template,
            output_format=output_format,
            progress=progress_callback(request),
            on_details=details_callback(request),
            timeout=settings.server.request_timeout_s,
        )
    except (JobRejected, JobCancelled, TranslationCancelled):
        raise
    except TimeoutError:
        return _with_cors(
            JSONResponse({"success": False, "message": "timeout"}, headers=CORS_HEADERS)
        )
    except (ImageDecodeError, TranslationError, RuntimeError, ValueError) as exc:
        log.warning("translate failed: %s", exc)
        return _with_cors(JSONResponse({"success": False, "message": str(exc)}))
    except Exception as exc:
        log.exception("unexpected translate failure")
        return _with_cors(JSONResponse({"success": False, "message": f"internal error: {exc}"}))
    finally:
        if translator is not None:
            close = getattr(translator, "close", None)
            if callable(close):
                close()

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
    payload = result_to_imagetrans(result, include_image=not without_image)
    payload.update(
        {
            "engine": result.engine,
            "model": result.model,
            "elapsedMs": result.elapsed_ms,
            "timings": result.timings,
            "sourceLang": result.source_lang,
            "targetLang": result.target_lang,
        }
    )
    return _finalize_translate(
        payload,
        return_type=return_type,
        callback=callback,
        image_bytes=result.image or None,
        media_type=result.media_type,
    )


@router.post("/translateRegion")
async def translate_region(
    request: Request, pipeline: PipelineDep, settings: SettingsDep
) -> Response:
    params = await _params(request)
    if not _authorized(request, params, settings):
        return _with_cors(
            JSONResponse({"success": False, "message": "unauthorized"}, status_code=401)
        )
    data = params.get("base64") or params.get("src") or ""
    if not data:
        return _with_cors(PlainTextResponse("missing base64"))
    if not _path_allowed(data, request, settings):
        return _with_cors(
            JSONResponse(
                {"success": False, "message": "file paths are disabled for remote clients"}
            )
        )
    source_lang = params.get("sourceLang") or settings.translate.source_lang
    target_lang = params.get("targetLang") or settings.translate.target_lang
    relayed = await _relay_region_response(
        request, settings, params, data=data, source_lang=source_lang, target_lang=target_lang
    )
    if relayed is not None:
        return relayed
    try:
        region = await run_cancellable(
            request,
            pipeline.translate_region,
            data,
            source_lang=source_lang,
            target_lang=target_lang,
            progress=progress_callback(request),
            on_details=details_callback(request),
            timeout=settings.server.request_timeout_s,
        )
    except (JobRejected, JobCancelled, TranslationCancelled):
        raise
    except TimeoutError:
        return _with_cors(JSONResponse({"success": False, "message": "timeout"}))
    except (ImageDecodeError, TranslationError, RuntimeError, ValueError) as exc:
        return _with_cors(JSONResponse({"success": False, "message": str(exc)}))
    set_monitor_summary(
        request,
        boxes=len(region.get("boxes", [])),
        engine=region.get("target", [{}])[0].get("engine", ""),
    )
    return _with_cors(JSONResponse({"success": True, "regionMap": region}))


@router.post("/image")
async def upload_image(request: Request) -> Response:
    # Internal endpoint in the reference server; accepted for compatibility.
    form = await request.form()
    upload = form.get("image")
    if upload is not None and hasattr(upload, "read"):
        await upload.read()  # type: ignore[union-attr]
    return _with_cors(PlainTextResponse("success"))


@router.get("/list")
async def list_instances(hub: DesktopRelayDep) -> Response:
    entries = [
        {
            "name": "pageglyph",
            "displayName": "default",
            "running": False,
            "version": IMAGETRANS_API_VERSION,
        }
    ]
    entries.extend(hub.list_entries())
    return _with_cors(JSONResponse(entries))


def _websocket_allowed(websocket: WebSocket, settings) -> bool:
    origin = websocket.headers.get("origin", "")
    if origin:
        parsed = urlparse(origin)
        host = (parsed.hostname or "").lower()
        request_host = (websocket.headers.get("host", "").split(":")[0] or "").strip("[]").lower()
        if (
            host
            and host not in {"127.0.0.1", "::1", "localhost", "testserver"}
            and parsed.scheme != "chrome-extension"
            and host != request_host
        ):
            return False
    if settings.server.public:
        token = settings.server.api_token
        auth = websocket.headers.get("authorization", "")
        supplied = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
        if not supplied:
            supplied = websocket.query_params.get("token", "")
        return bool(
            token is not None
            and supplied
            and secrets.compare_digest(supplied, token.get_secret_value())
        )
    return True


def _ws_secret_ok(settings, name: str, secret: str) -> bool:
    """Enforce the optional ``ws_secret`` file for ``default*`` names."""
    if not name.startswith("default"):
        return True
    try:
        expected = (Path(settings.home) / "ws_secret").read_text(encoding="utf-8").strip()
    except OSError:
        return True
    if not expected:
        return True
    return secrets.compare_digest(secret, expected)


@router.websocket("/imagetrans")
async def desktop_relay_ws(websocket: WebSocket) -> None:
    # HTTP ``Request`` dependencies are not injected for WebSocket routes, so
    # resolve settings/hub from app state directly.
    settings = websocket.app.state.settings
    hub = getattr(websocket.app.state, "desktop_relay", None)
    if hub is None:
        hub = DesktopRelayHub()
        websocket.app.state.desktop_relay = hub
    if not _websocket_allowed(websocket, settings):
        await websocket.close(code=4403)
        return
    await websocket.accept()
    instance = hub.connect(websocket)
    try:
        while True:
            text = await websocket.receive_text()
            try:
                message = json.loads(text)
            except ValueError:
                log.warning("desktop relay: malformed frame ignored")
                continue
            if not isinstance(message, dict) or message.get("type") != "event":
                continue
            event = str(message.get("event") or "")
            raw_params = message.get("params")
            params = raw_params if isinstance(raw_params, dict) else {}
            if event == "set_name_and_password":
                name = str(params.get("name") or "")
                secret = str(params.get("secret") or "")
                if not _ws_secret_ok(settings, name, secret):
                    await websocket.close(code=1008)
                    return
                await hub.register(instance, name, str(params.get("password") or ""))
            elif event == "set_running":
                hub.set_running(instance, _ws_param_bool(params.get("running")))
            elif event == "keep_alive":
                await websocket.send_text(
                    json.dumps({"etype": "runFunction", "prop": "heartbeatReceived", "value": None})
                )
            elif event == "set_translated":
                hub.complete(instance, params)
            elif event == "close_server":
                # No unauthenticated remote shutdown by default.
                log.info("desktop relay: close_server received and ignored")
            else:
                log.debug("desktop relay: unknown event %r ignored", event)
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        hub.disconnect(instance)
||||||| 45fe301
async def list_instances() -> Response:
    return _with_cors(
        JSONResponse(
            [
                {
                    "name": "pageglyph",
                    "displayName": "default",
                    "running": False,
                    "version": IMAGETRANS_API_VERSION,
                }
            ]
        )
    )



@router.get("/version")
async def version() -> Response:
    # API compatibility version expected by ImageTrans clients.
    return _with_cors(PlainTextResponse(IMAGETRANS_API_VERSION))


@router.get("/stats")
async def stats(pipeline: PipelineDep) -> Response:
    return _with_cors(JSONResponse(pipeline.cache.stats()))


@router.get("/index")
async def index() -> Response:
    return RedirectResponse("/", status_code=307)


@router.get("/translator")
async def translator_page() -> Response:
    return HTMLResponse(_translator_html())


@router.get("/scantranslator")
async def scan_translator_page() -> Response:
    return HTMLResponse(_scan_html())


@router.get("/settings")
async def settings_page(settings: SettingsDep) -> Response:
    return HTMLResponse(_settings_html(settings))


def _translator_html() -> str:
    return """<!doctype html><html><head><meta charset="utf-8">
<title>PageGlyph translator</title>
<style>body{font:15px system-ui;margin:2rem;max-width:52rem}textarea{width:100%;height:9rem}
img{max-width:100%;margin-top:1rem}</style></head><body>
<h1>PageGlyph translator</h1>
<p>Drop an image or choose one. Translation happens locally.</p>
<input type="file" id="f" accept="image/*">
<div><label>Source <input id="s" value="auto" size="6"></label>
<label>Target <input id="t" value="en" size="6"></label></div>
<p><button id="go">Translate</button></p><div id="out"></div>
<script>
document.getElementById('go').onclick=async()=>{
 const file=document.getElementById('f').files[0]; if(!file)return;
 const data=await new Promise(r=>{const fr=new FileReader();fr.onload=()=>r(fr.result);fr.readAsDataURL(file)});
 const body=new URLSearchParams({src:data,sourceLang:document.getElementById('s').value,targetLang:document.getElementById('t').value});
 const res=await fetch('/translate',{method:'POST',body});
 const j=await res.json(); const out=document.getElementById('out');
 out.innerHTML=''; if(!j.success){out.textContent=j.message;return}
 if(j.img){const img=new Image();img.src='data:image/jpeg;base64,'+j.img;out.appendChild(img)}
 const pre=document.createElement('pre');pre.textContent=JSON.stringify(j.imgMap,null,2);out.appendChild(pre);
};
</script></body></html>"""


def _scan_html() -> str:
    return """<!doctype html><html><head><meta charset="utf-8"><title>PageGlyph scan translator</title>
<style>body{font:15px system-ui;margin:2rem}video,canvas{max-width:100%;display:block}</style></head>
<body><h1>Scan translator</h1><p>Point the camera at text. Frames never leave this device except to the local PageGlyph server.</p>
<video id="v" autoplay playsinline></video><canvas id="c" hidden></canvas><pre id="o"></pre>
<script>
(async()=>{const v=document.getElementById('v'),c=document.getElementById('c'),o=document.getElementById('o');
try{const s=await navigator.mediaDevices.getUserMedia({video:{facingMode:'environment'}});v.srcObject=s}catch(e){o.textContent='Camera unavailable: '+e;return}
setInterval(async()=>{if(!v.videoWidth)return;c.width=v.videoWidth;c.height=v.videoHeight;c.getContext('2d').drawImage(v,0,0);
const data=c.toDataURL('image/jpeg',0.9);const body=new URLSearchParams({base64:data,sourceLang:'auto',targetLang:'en'});
try{const r=await fetch('/translateRegion',{method:'POST',body});const j=await r.json();
o.textContent=j.success?(j.regionMap.target[0]?.text||'No text'):j.message}catch(e){o.textContent=String(e)}},2500)})();
</script></body></html>"""


def _settings_html(settings: Any) -> str:
    token_state = "configured" if settings.server.api_token else "not set"
    return f"""<!doctype html><html><head><meta charset="utf-8"><title>PageGlyph settings</title>
<style>body{{font:15px system-ui;margin:2rem;max-width:46rem}}code{{background:#eee;padding:.1rem .3rem}}</style></head>
<body><h1>PageGlyph settings</h1>
<p>Server: <code>{settings.server.host}:{settings.server.port}</code> · API token: {token_state}</p>
<p>OCR: <code>{settings.ocr.provider}</code> · Translation: <code>{settings.translate.provider}</code>
<code>{settings.translate.model or "auto"}</code></p>
<p>Config file: <code>{settings.home / "config.toml"}</code></p>
<p>For the official ImageTrans extension use <code>http://127.0.0.1:{settings.server.port}</code> as the server URL.</p>
<p><a href="/">Open the PageGlyph workbench</a> · <a href="/docs">API docs</a></p>
</body></html>"""
