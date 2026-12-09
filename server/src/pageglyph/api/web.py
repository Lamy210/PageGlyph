"""Browser-like web translation UI and the reverse proxy behind it.

The proxy serves the target HTML from the PageGlyph origin, keeps relative URLs
working with a ``<base>`` element, and injects a bridge script.  The iframe is
sandboxed without ``allow-same-origin`` (and the response carries a CSP
``sandbox`` directive), so third-party scripts cannot read PageGlyph storage or
cookies.  Translation requests travel by postMessage to the shell.
"""

from __future__ import annotations

import asyncio
import base64
import html as html_lib
import json
import logging
import re
import secrets
import threading
import time
from contextlib import suppress
from pathlib import Path
from typing import Any
from urllib.parse import quote, urljoin, urlparse

import httpx
from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response

from pageglyph import __version__
from pageglyph.api.deps import PipelineDep, SettingsDep, WebAuthDep
from pageglyph.core.lang import NAMES, normalize
from pageglyph.core.netguard import FetchError, validate_public_url
from pageglyph.image.io import ImageDecodeError, sniff_image_type
from pageglyph.translate.base import TranslationCancelled, TranslationError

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

MANGADEX_API = "https://api.mangadex.org"
_CHAPTER_RE = re.compile(r"/chapter/([0-9a-fA-F-]{36})")
_UUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)
_MANGA_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_MANGA_TTL = 300.0
_NEIGHBOR_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_FEED_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}

_DESKTOP_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36 PageGlyphWeb"
)
#: MangaDex's edge challenges browser-like UAs that lack a full browser
#: fingerprint, but accepts a plain client UA.  Keep this separate from the
#: general proxy UA.
_MANGA_UA = "PageGlyph/0.1 (local manga reader)"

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
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
        current = url
        for _ in range(max(1, settings.web.max_redirects) + 1):
            await asyncio.to_thread(
                validate_public_url,
                current,
                allow_private=settings.web.allow_private_fetch,
            )
            try:
                async with client.stream("GET", current, headers=headers) as response:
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
            except httpx.HTTPError as exc:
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


def parse_mangadex_manga(value: str) -> str | None:
    text = value.strip() if isinstance(value, str) else ""
    parsed = urlparse(text)
    if parsed.scheme not in {"http", "https"}:
        return None
    host = (parsed.hostname or "").lower()
    if host != "mangadex.org" and not host.endswith(".mangadex.org"):
        return None
    match = re.search(r"/title/([0-9a-fA-F-]{36})", parsed.path)
    return match.group(1).lower() if match else None


def parse_mangadex_chapter(value: str) -> str | None:
    text = value.strip() if isinstance(value, str) else ""
    if _UUID_RE.match(text):
        return text.lower()
    parsed = urlparse(text)
    if parsed.scheme not in {"http", "https"}:
        return None
    host = (parsed.hostname or "").lower()
    if host != "mangadex.org" and not host.endswith(".mangadex.org"):
        return None
    match = _CHAPTER_RE.search(parsed.path)
    return match.group(1).lower() if match else None


def _cache_store(
    cache: dict[str, tuple[float, dict[str, Any]]], key: str, value: dict[str, Any]
) -> None:
    """Store a value and keep the small cache bounded."""
    cache[key] = (time.time(), value)
    if len(cache) > 256:
        oldest = min(cache, key=lambda item: cache[item][0])
        cache.pop(oldest, None)


async def _mangadex_json(path: str) -> dict[str, Any]:
    url = f"{MANGADEX_API}{path}"
    async with httpx.AsyncClient(timeout=20.0, follow_redirects=False) as client:
        current = url
        for _ in range(4):
            # Validate every hop so a compromised API/DNS response cannot
            # redirect the server to a loopback or private address.
            await asyncio.to_thread(validate_public_url, current)
            try:
                response = await client.get(
                    current,
                    headers={"User-Agent": _MANGA_UA, "Accept": "application/json"},
                )
            except httpx.HTTPError as exc:
                raise FetchError("MangaDex API request failed", 502) from exc
            if response.is_redirect:
                location = response.headers.get("location")
                if not location:
                    raise FetchError("MangaDex redirect has no location", 502)
                current = urljoin(current, location)
                continue
            if response.status_code >= 400:
                raise FetchError(f"MangaDex API returned HTTP {response.status_code}", 502)
            try:
                return response.json()
            except ValueError as exc:
                raise FetchError("MangaDex API returned invalid JSON", 502) from exc
        raise FetchError("too many MangaDex redirects", 502)


async def fetch_mangadex_chapter(chapter_id: str, *, force: bool = False) -> dict[str, Any]:
    if not _UUID_RE.match(chapter_id):
        raise FetchError("invalid chapter id", 400)
    now = time.time()
    cached = _MANGA_CACHE.get(chapter_id)
    if cached and not force and now - cached[0] < _MANGA_TTL:
        return cached[1]
    at_home = await _mangadex_json(f"/at-home/server/{chapter_id}")
    if at_home.get("result") != "ok":
        raise FetchError("MangaDex did not return page data", 502)
    base_url = str(at_home.get("baseUrl") or "")
    chapter = at_home.get("chapter") or {}
    page_hash = str(chapter.get("hash") or "")
    names = chapter.get("data") or []
    if not base_url or not page_hash or not names:
        raise FetchError("chapter has no pages (external or unavailable)", 404)
    await asyncio.to_thread(validate_public_url, base_url)
    title = ""
    chapter_number = ""
    volume = ""
    language = ""
    original_language = ""
    manga_id = ""
    try:
        meta = await _mangadex_json(f"/chapter/{chapter_id}?includes[]=manga")
        attributes = (meta.get("data") or {}).get("attributes") or {}
        chapter_number = str(attributes.get("chapter") or "")
        volume = str(attributes.get("volume") or "")
        language = str(attributes.get("translatedLanguage") or "")
        for relation in (meta.get("data") or {}).get("relationships") or []:
            if relation.get("type") == "manga":
                attributes = relation.get("attributes") or {}
                titles = attributes.get("title")
                if isinstance(titles, dict):
                    title = titles.get("en") or next(iter(titles.values()), "")
                original_language = str(attributes.get("originalLanguage") or "")
                manga_id = str(relation.get("id") or "")
                break
    except FetchError:
        pass
    data = {
        "chapterId": chapter_id,
        "title": title,
        "chapter": chapter_number,
        "volume": volume,
        "translatedLanguage": language,
        "originalLanguage": original_language,
        "mangaId": manga_id,
        "pageCount": len(names),
        "pages": [{"index": index, "filename": name} for index, name in enumerate(names)],
        # Private fields used by the page endpoint; stripped from the public JSON.
        "_baseUrl": base_url,
        "_hash": page_hash,
        "_mangaId": manga_id,
    }
    _cache_store(_MANGA_CACHE, chapter_id, data)
    return data


async def fetch_mangadex_feed(manga_id: str, language: str) -> list[dict[str, Any]]:
    """Fetch every available chapter page of a manga feed (500 at a time)."""
    if not _UUID_RE.match(manga_id):
        raise FetchError("invalid manga id", 400)
    key = f"{manga_id}:{language}"
    now = time.time()
    cached = _FEED_CACHE.get(key)
    if cached and now - cached[0] < _MANGA_TTL:
        return cached[1]["entries"]
    entries: list[dict[str, Any]] = []
    offset = 0
    for _ in range(6):
        feed = await _mangadex_json(
            f"/manga/{quote(manga_id, safe='')}/feed"
            f"?translatedLanguage[]={quote(language, safe='')}"
            "&order[volume]=asc&order[chapter]=asc"
            "&includes[]=scanlation_group"
            f"&limit=500&offset={offset}"
        )
        data = feed.get("data") or []
        for item in data:
            attributes = item.get("attributes") or {}
            if attributes.get("externalUrl"):
                continue
            try:
                pages = int(attributes.get("pages") or 0)
            except (TypeError, ValueError):
                pages = 0
            if pages <= 0:
                continue
            group = ""
            for relation in item.get("relationships") or []:
                if relation.get("type") == "scanlation_group":
                    group = str((relation.get("attributes") or {}).get("name") or "")
                    break
            entries.append(
                {
                    "id": str(item.get("id") or ""),
                    "chapter": str(attributes.get("chapter") or ""),
                    "volume": str(attributes.get("volume") or ""),
                    "title": str(attributes.get("title") or ""),
                    "pages": pages,
                    "group": group,
                }
            )
        if len(data) < 500:
            break
        offset += 500
    _cache_store(_FEED_CACHE, key, {"entries": entries})
    return entries


async def fetch_mangadex_manga(manga_id: str, language: str = "en") -> dict[str, Any]:
    if not _UUID_RE.match(manga_id):
        raise FetchError("invalid manga id", 400)
    meta = await _mangadex_json(f"/manga/{quote(manga_id, safe='')}?includes[]=cover_art")
    data = meta.get("data") or {}
    attributes = data.get("attributes") or {}
    titles = attributes.get("title")
    title = ""
    if isinstance(titles, dict):
        title = titles.get("en") or next(iter(titles.values()), "")
    available = attributes.get("availableTranslatedLanguages") or []
    languages = [str(item) for item in available if isinstance(item, str)] or [language]
    selected = language if language in languages else languages[0]
    chapters = await fetch_mangadex_feed(manga_id, selected)
    return {
        "mangaId": manga_id,
        "title": title,
        "originalLanguage": str(attributes.get("originalLanguage") or ""),
        "languages": languages,
        "language": selected,
        "chapterCount": len(chapters),
        "chapters": chapters,
    }


async def fetch_mangadex_neighbors(chapter_id: str) -> dict[str, Any]:
    now = time.time()
    cached = _NEIGHBOR_CACHE.get(chapter_id)
    if cached and now - cached[0] < _MANGA_TTL:
        return cached[1]
    chapter = await fetch_mangadex_chapter(chapter_id)
    manga_id = str(chapter.get("_mangaId") or "")
    language = str(chapter.get("translatedLanguage") or "en")
    if not manga_id:
        result = {"previous": None, "next": None}
        _cache_store(_NEIGHBOR_CACHE, chapter_id, result)
        return result
    entries = await fetch_mangadex_feed(manga_id, language)
    # The feed is already ordered by volume/chapter; preserve that order rather
    # than re-sorting entries that mix volumes and volume-less chapters.
    index = next((i for i, entry in enumerate(entries) if entry["id"] == chapter_id), -1)
    previous = entries[index - 1] if index > 0 else None
    following = entries[index + 1] if 0 <= index < len(entries) - 1 else None
    result = {"previous": previous, "next": following}
    _cache_store(_NEIGHBOR_CACHE, chapter_id, result)
    return result


async def fetch_mangadex_image(
    chapter_id: str, page: int, settings: Any, *, force: bool = False
) -> tuple[bytes, str]:
    limit = max(1, settings.server.max_upload_mb) * 1024 * 1024
    headers = {"User-Agent": _MANGA_UA, "Referer": "https://mangadex.org/"}
    last_error: FetchError | None = None
    async with httpx.AsyncClient(timeout=30.0) as client:
        for attempt in range(2):
            chapter = await fetch_mangadex_chapter(chapter_id, force=force or attempt > 0)
            pages = chapter["pages"]
            if page < 0 or page >= len(pages):
                raise FetchError("page is out of range", 404)
            base_url = str(chapter.get("_baseUrl") or "")
            page_hash = str(chapter.get("_hash") or "")
            filename = pages[page]["filename"]
            if not base_url or not page_hash:
                last_error = FetchError("chapter page URL is missing", 502)
                continue
            url = f"{base_url}/data/{page_hash}/{filename}"
            await asyncio.to_thread(
                validate_public_url,
                url,
                allow_private=settings.web.allow_private_fetch,
            )
            try:
                async with client.stream("GET", url, headers=headers) as response:
                    if response.status_code in {403, 404} and attempt == 0:
                        last_error = FetchError(
                            f"image CDN returned HTTP {response.status_code}", 502
                        )
                        continue
                    if response.status_code >= 400:
                        raise FetchError(f"image CDN returned HTTP {response.status_code}", 502)
                    buffer = bytearray()
                    async for chunk in response.aiter_bytes():
                        buffer.extend(chunk)
                        if len(buffer) > limit:
                            raise FetchError("page image is too large", 413)
            except httpx.HTTPError as exc:
                last_error = FetchError("page image fetch failed", 502)
                if attempt == 0:
                    continue
                raise last_error from exc
            if not buffer:
                last_error = FetchError("page image was empty", 502)
                continue
            media_type = sniff_image_type(bytes(buffer))
            if media_type is None:
                raise FetchError("page did not return an image", 415)
            return bytes(buffer), media_type
    raise last_error or FetchError("page image fetch failed", 502)


@router.get("/web/manga/mangadex/chapter/{chapter_id}", include_in_schema=False)
async def manga_chapter(chapter_id: str, _auth: WebAuthDep) -> JSONResponse:
    try:
        data = await fetch_mangadex_chapter(chapter_id)
    except FetchError as exc:
        return JSONResponse({"error": str(exc)}, status_code=exc.status)
    public = {key: value for key, value in data.items() if not key.startswith("_")}
    return JSONResponse(public)


@router.get("/web/manga/mangadex/chapter/{chapter_id}/neighbors", include_in_schema=False)
async def manga_neighbors(chapter_id: str, _auth: WebAuthDep) -> JSONResponse:
    try:
        data = await fetch_mangadex_neighbors(chapter_id)
    except FetchError as exc:
        return JSONResponse({"error": str(exc)}, status_code=exc.status)
    return JSONResponse(data)


@router.get("/web/manga/mangadex/manga/{manga_id}", include_in_schema=False)
async def manga_title(manga_id: str, _auth: WebAuthDep, lang: str = "en") -> JSONResponse:
    try:
        data = await fetch_mangadex_manga(manga_id, (lang or "en").strip().lower())
    except FetchError as exc:
        return JSONResponse({"error": str(exc)}, status_code=exc.status)
    return JSONResponse(data)


@router.get("/web/manga/mangadex/original/{chapter_id}/{page}", include_in_schema=False)
async def manga_original(
    chapter_id: str, page: int, settings: SettingsDep, _auth: WebAuthDep
) -> Response:
    try:
        data, media_type = await fetch_mangadex_image(chapter_id, page, settings)
    except FetchError as exc:
        return JSONResponse({"error": str(exc)}, status_code=exc.status)
    return Response(
        content=data,
        media_type=media_type,
        headers={"Cache-Control": "private, max-age=86400"},
    )


@router.get("/web/manga/mangadex/page/{chapter_id}/{page}", include_in_schema=False)
async def manga_page(
    request: Request,
    chapter_id: str,
    page: int,
    pipeline: PipelineDep,
    settings: SettingsDep,
    _auth: WebAuthDep,
    sourceLang: str = "",
    targetLang: str = "",
    format: str = "jpeg",
) -> Response:
    source = normalize(sourceLang or settings.translate.source_lang)
    target = normalize(targetLang or settings.translate.target_lang)
    cancel = threading.Event()

    async def watch_disconnect() -> None:
        while True:
            if await request.is_disconnected():
                cancel.set()
                return
            await asyncio.sleep(1)

    watcher = asyncio.create_task(watch_disconnect())
    try:
        data, _media_type = await fetch_mangadex_image(chapter_id, page, settings)
        result = await asyncio.wait_for(
            asyncio.to_thread(
                pipeline.translate_image,
                data,
                source_lang=source,
                target_lang=target,
                output_format=format if format in {"jpeg", "png", "webp"} else "jpeg",
                cancel_event=cancel,
            ),
            timeout=settings.server.request_timeout_s,
        )
    except FetchError as exc:
        return JSONResponse({"error": str(exc)}, status_code=exc.status)
    except ImageDecodeError as exc:
        return JSONResponse({"error": str(exc)}, status_code=415)
    except TranslationCancelled:
        cancel.set()
        return JSONResponse({"error": "page translation cancelled"}, status_code=504)
    except TranslationError as exc:
        return JSONResponse({"error": str(exc)}, status_code=502)
    except TimeoutError:
        cancel.set()
        return JSONResponse({"error": "page translation cancelled"}, status_code=504)
    finally:
        watcher.cancel()
        with suppress(asyncio.CancelledError):
            await watcher
    meta = base64.b64encode(
        json.dumps(
            {
                "width": result.width,
                "height": result.height,
                "groups": len(result.groups),
                "engine": result.engine,
                "model": result.model,
                "cached": result.cached,
                "timings": result.timings,
            },
            ensure_ascii=False,
        ).encode("utf-8")
    ).decode("ascii")
    return Response(
        content=result.image,
        media_type=result.media_type,
        headers={
            "X-PageGlyph-Meta": meta,
            "X-PageGlyph-Engine": result.engine,
            "X-PageGlyph-Cached": "1" if result.cached else "0",
            "Cache-Control": "private, max-age=3600",
        },
    )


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
