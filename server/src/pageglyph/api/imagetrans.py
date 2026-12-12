"""ImageTrans-compatible HTTP endpoints.

Implemented from the public API description and observed client behaviour.  No
GPL code from the ImageTrans extension is copied.  The goal is drop-in
compatibility with the official Chrome/Firefox extension, ImageTrans Android
and simple curl/scripts.
"""

from __future__ import annotations

import base64
import json
import logging
import secrets
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import (
    HTMLResponse,
    JSONResponse,
    PlainTextResponse,
    RedirectResponse,
    Response,
)
from starlette.datastructures import UploadFile as StarletteUploadFile

from pageglyph import __version__
from pageglyph.api.deps import (
    PipelineDep,
    SettingsDep,
    details_callback,
    progress_callback,
    record_timings,
    run_cancellable,
    set_monitor_summary,
)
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
    if return_type == "html":
        if not result.image:
            return _with_cors(PlainTextResponse("image output is disabled (withoutImage=true)"))
        encoded = base64.b64encode(result.image).decode("ascii")
        html = f'<img src="data:{result.media_type};base64,{encoded}" alt="result" />'
        return _with_cors(HTMLResponse(html))
    if callback:
        return _with_cors(
            Response(
                content=f"{callback}({json.dumps(payload, ensure_ascii=False)})",
                media_type="text/html",
            )
        )
    return _with_cors(JSONResponse(payload))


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
async def list_instances(request: Request) -> Response:
    instances: list[dict[str, Any]] = [
        {
            "name": "pageglyph",
            "displayName": "default",
            "running": False,
            "version": IMAGETRANS_API_VERSION,
        }
    ]
    # Desktop clients registered over the WebSocket relay appear here for as
    # long as their socket is connected.
    registry = getattr(request.app.state, "desktop_instances", None)
    if registry is not None:
        for item in registry.snapshot():
            item["version"] = IMAGETRANS_API_VERSION
            instances.append(item)
    return _with_cors(JSONResponse(instances))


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
