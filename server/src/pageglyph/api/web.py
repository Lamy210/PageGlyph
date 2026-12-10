"""Browser-like web translation UI and the reverse proxy behind it.

The proxy serves the target HTML from the PageGlyph origin, keeps relative URLs
working with a ``<base>`` element, and injects a bridge script.  The iframe is
sandboxed without ``allow-same-origin`` (and the response carries a CSP
``sandbox`` directive), so third-party scripts cannot read PageGlyph storage or
cookies.  Translation requests travel by postMessage to the shell.
"""

from __future__ import annotations

import asyncio
import html as html_lib
import json
import logging
import re
import secrets
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

import httpx
from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

from pageglyph import __version__
from pageglyph.api.deps import BodyTooLarge, SettingsDep, WebAuthDep
from pageglyph.core.lang import NAMES
from pageglyph.core.netguard import (
    FetchError,
    pinned_async_client,
    validate_peer,
    validate_public_url,
)

log = logging.getLogger(__name__)

router = APIRouter(tags=["web"])
WEB_DIR = Path(__file__).resolve().parent.parent / "web"
REPO_ROOT = Path(__file__).resolve().parents[4]

_BASE_RE = re.compile(r"<base\b[^>]*>", re.I)
_META_CSP_RE = re.compile(
    r"<meta[^>]+http-equiv\s*=\s*[\"']?content-security-policy[\"']?[^>]*>", re.I
)
_HEAD_RE = re.compile(r"(<head\b[^>]*>)", re.I)
_BODY_END_RE = re.compile(r"</body\s*>", re.I)
_HTML_HINT_RE = re.compile(r"^\s*(?:<!doctype\s+html|<html\b)", re.I)
_CHARSET_RE = re.compile(rb"charset\s*=\s*[\"']?([a-zA-Z0-9_.:-]+)", re.I)

_DESKTOP_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36 PageGlyphWeb"
)
_PROXY_HEADERS = {
    "Content-Security-Policy": (
        "sandbox allow-scripts allow-forms allow-popups allow-modals; frame-ancestors 'self'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}


def _bridge_script() -> str:
    path = WEB_DIR / "bridge.js"
    try:
        return path.read_text(encoding="utf-8").replace("</script", "<\\/script")
    except OSError:
        return "/* PageGlyph bridge is missing */"


def _error_page(message: str, url: str = "") -> str:
    safe_message = html_lib.escape(message)
    safe_url = html_lib.escape(url)
    return f"""<!doctype html><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>PageGlyph — cannot load page</title>
<style>
body{{font:15px/1.5 ui-sans-serif,system-ui,-apple-system,sans-serif;margin:0;
background:#f6f7f5;color:#1d2b27;display:grid;place-items:center;min-height:100vh}}
main{{max-width:560px;padding:32px;background:#fff;border:1px solid #d8ded9;border-radius:14px}}
h1{{font-size:18px;margin:0 0 12px}} p{{margin:0 0 8px}} code{{word-break:break-all;font-size:12px}}
</style>
<main><h1>This page could not be loaded</h1><p>{safe_message}</p>
{("<p><code>" + safe_url + "</code></p>") if safe_url else ""}
<p>Try another URL, or open the site directly if it blocks proxying.</p></main>"""


def _decode_html(raw: bytes, header_encoding: str | None = None) -> str:
    """Decode HTML using the meta charset, then the header, then UTF-8.

    Many Japanese sites omit a charset header and rely on
    ``<meta charset="shift_jis">``; decoding those as UTF-8 produces mojibake.
    """
    match = _CHARSET_RE.search(raw[:4096])
    if match:
        try:
            return raw.decode(match.group(1).decode("ascii", "ignore"), errors="replace")
        except LookupError:
            pass
    if header_encoding:
        try:
            return raw.decode(header_encoding, errors="replace")
        except LookupError:
            pass
    return raw.decode("utf-8", errors="replace")


def _inject(html: str, final_url: str, nonce: str) -> str:
    html = _BASE_RE.sub("", html)
    html = _META_CSP_RE.sub("", html)
    base = f'<base href="{html_lib.escape(final_url, quote=True)}">'
    if _HEAD_RE.search(html):
        html = _HEAD_RE.sub(lambda match: match.group(1) + base, html, count=1)
    else:
        html = base + html
    config = json.dumps({"nonce": nonce, "url": final_url}).replace("</", "<\\/")
    script = f"<script>window.__PAGEGLYPH__={config};</script><script>{_bridge_script()}</script>"
    if _BODY_END_RE.search(html):
        html = _BODY_END_RE.sub(lambda match: script + match.group(0), html, count=1)
    else:
        html += script
    return html


async def fetch_html(url: str, settings: Any) -> tuple[str, str]:
    """Fetch an HTML page with redirect/SSRF/size checks."""
    limit = max(1, settings.web.max_html_mb) * 1024 * 1024
    timeout = min(float(settings.web.timeout_s), 60.0)
    headers = {
        "User-Agent": _DESKTOP_UA,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.8",
    }
    async with pinned_async_client(
        allow_private=settings.web.allow_private_fetch, timeout=timeout
    ) as client:
        current = url
        for _ in range(max(1, settings.web.max_redirects) + 1):
            await asyncio.to_thread(
                validate_public_url,
                current,
                allow_private=settings.web.allow_private_fetch,
            )
            try:
                async with client.stream("GET", current, headers=headers) as response:
                    validate_peer(
                        response.extensions,
                        allow_private=settings.web.allow_private_fetch,
                    )
                    if response.is_redirect:
                        location = response.headers.get("location")
                        if not location:
                            raise FetchError("redirect has no location", 502)
                        current = urljoin(current, location)
                        continue
                    if response.status_code >= 400:
                        raise FetchError(f"upstream returned HTTP {response.status_code}", 502)
                    content_type = (
                        response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
                    )
                    declared = response.headers.get("content-length")
                    if declared and declared.isdigit() and int(declared) > limit:
                        raise FetchError("page is too large", 413)
                    body = bytearray()
                    async for chunk in response.aiter_bytes():
                        body.extend(chunk)
                        if len(body) > limit:
                            raise FetchError("page is too large", 413)
                    text = _decode_html(bytes(body), response.charset_encoding)
                    if content_type not in {
                        "text/html",
                        "application/xhtml+xml",
                    } and not _HTML_HINT_RE.match(text):
                        raise FetchError("the URL did not return an HTML page", 415)
                    return text, str(response.url)
            except httpx.TimeoutException as exc:
                raise FetchError("upstream timed out", 504) from exc
            except (httpx.HTTPError, httpx.InvalidURL) as exc:
                raise FetchError("could not fetch the page", 502) from exc
        raise FetchError("too many redirects", 502)


def _vendor_bundle(settings: Any) -> Path | None:
    candidates = [
        WEB_DIR / "vendor" / "webllm.js",
        REPO_ROOT / "extension" / "dist" / "chrome" / "vendor" / "webllm.js",
        Path(settings.home) / "models" / "webllm" / "webllm.js",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


@router.get("/web", response_class=HTMLResponse, include_in_schema=False)
async def web_shell(settings: SettingsDep) -> HTMLResponse:
    if not settings.web.enabled:
        return HTMLResponse(_error_page("The web UI is disabled."), status_code=404)
    page = (WEB_DIR / "browser.html").read_text(encoding="utf-8")
    page = page.replace("{{VERSION}}", __version__)
    return HTMLResponse(page, headers={"Cache-Control": "no-store"})


LAB_DIR = WEB_DIR / "lab"


@router.get("/web/lab", response_class=HTMLResponse, include_in_schema=False)
async def web_lab(settings: SettingsDep) -> HTMLResponse:
    if not settings.web.enabled:
        return HTMLResponse(_error_page("The web UI is disabled."), status_code=404)
    page = (LAB_DIR / "lab.html").read_text(encoding="utf-8")
    return HTMLResponse(
        page.replace("{{VERSION}}", __version__), headers={"Cache-Control": "no-store"}
    )


@router.get("/web/lab/config", include_in_schema=False)
async def web_lab_config() -> JSONResponse:
    vendor = LAB_DIR / "vendor"
    manifest_path = vendor / "manifest.json"
    manifest = None
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            manifest = None
    return JSONResponse(
        {
            "available": (vendor / "paddleocr.js").is_file(),
            "manifest": manifest,
        }
    )


@router.get("/web/lab/{asset:path}", include_in_schema=False)
async def web_lab_asset(asset: str) -> FileResponse:
    base = LAB_DIR.resolve()
    target = (LAB_DIR / asset).resolve()
    if not target.is_relative_to(base) or not target.is_file():
        return JSONResponse({"error": "not found"}, status_code=404)
    suffix = target.suffix.lower()
    media = {
        ".js": "text/javascript",
        ".mjs": "text/javascript",
        ".css": "text/css",
        ".json": "application/json",
        ".wasm": "application/wasm",
        ".tar": "application/x-tar",
    }.get(suffix, "application/octet-stream")
    return FileResponse(target, media_type=media)


@router.get("/web/browser.js", include_in_schema=False)
async def web_script() -> FileResponse:
    return FileResponse(WEB_DIR / "browser.js", media_type="text/javascript")


@router.get("/web/browser.css", include_in_schema=False)
async def web_styles() -> FileResponse:
    return FileResponse(WEB_DIR / "browser.css", media_type="text/css")


@router.get("/web/bridge.js", include_in_schema=False)
async def web_bridge() -> FileResponse:
    return FileResponse(WEB_DIR / "bridge.js", media_type="text/javascript")


@router.get("/web/config", include_in_schema=False)
async def web_config(settings: SettingsDep) -> JSONResponse:
    languages = [{"code": code, "name": name} for code, name in NAMES.items()]
    return JSONResponse(
        {
            "enabled": settings.web.enabled,
            "allowPrivateFetch": settings.web.allow_private_fetch,
            "sourceLangs": languages,
            "targetLangs": languages,
            "browserAI": _vendor_bundle(settings) is not None,
            "tokenRequired": bool(settings.server.api_token),
        }
    )


@router.get("/web/vendor/webllm.js", include_in_schema=False)
async def web_vendor(settings: SettingsDep) -> FileResponse:
    bundle = _vendor_bundle(settings)
    if bundle is None:
        return JSONResponse({"error": "WebLLM bundle is not installed"}, status_code=404)
    return FileResponse(bundle, media_type="text/javascript")


@router.post("/web/session", include_in_schema=False)
async def web_session(request: Request, settings: SettingsDep) -> JSONResponse:
    """Set an HttpOnly cookie so the sandboxed iframe can reach the proxy.

    The cookie is same-site and scoped to /web; page scripts cannot read it.
    Without a configured token this is a no-op local session.
    """
    try:
        body = await request.json()
    except BodyTooLarge:
        raise
    except Exception:
        body = {}
    token = settings.server.api_token
    supplied = str(body.get("token") or "")
    if token and token.get_secret_value():
        expected = token.get_secret_value()
        if not secrets.compare_digest(supplied, expected):
            return JSONResponse({"error": "invalid token"}, status_code=401)
        response = JSONResponse({"ok": True})
        response.set_cookie(
            "pageglyph_web",
            supplied,
            httponly=True,
            samesite="strict",
            path="/web",
            secure=bool(settings.server.tls_cert),
        )
        return response
    return JSONResponse({"ok": True})


@router.get("/web/proxy", response_class=HTMLResponse, include_in_schema=False)
async def web_proxy(url: str, settings: SettingsDep, _auth: WebAuthDep) -> HTMLResponse:
    if not settings.web.enabled:
        return HTMLResponse(_error_page("The web UI is disabled."), status_code=404)
    try:
        page, final_url = await fetch_html(url, settings)
    except FetchError as exc:
        return HTMLResponse(
            _error_page(str(exc), url), status_code=exc.status, headers=_PROXY_HEADERS
        )
    except Exception:
        log.exception("web proxy failed")
        return HTMLResponse(
            _error_page("Unexpected proxy error", url), status_code=500, headers=_PROXY_HEADERS
        )
    nonce = secrets.token_urlsafe(18)
    return HTMLResponse(_inject(page, final_url, nonce), headers=_PROXY_HEADERS)
