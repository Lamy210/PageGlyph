from __future__ import annotations

import asyncio

import pytest


def test_web_shell_has_browser_chrome(client):
    response = client.get("/web")
    assert response.status_code == 200
    body = response.text
    assert 'id="url"' in body
    assert 'id="back"' in body
    assert 'id="translate"' in body
    assert 'id="panel"' in body
    assert "/web/browser.js" in body


def test_web_config_reports_languages(client):
    body = client.get("/web/config").json()
    assert body["enabled"] is True
    assert any(item["code"] == "ja" for item in body["sourceLangs"])
    assert body["browserAI"] in {True, False}


def test_web_proxy_injects_base_bridge_and_sandbox(client, monkeypatch):
    from pageglyph.api import web

    async def fake_fetch(url, settings):
        return (
            '<!doctype html><html><head><base href="https://old.example/">'
            '<meta http-equiv="Content-Security-Policy" content="default-src none">'
            "</head><body><p>Hello</p></body></html>",
            "https://example.com/final/page",
        )

    monkeypatch.setattr(web, "fetch_html", fake_fetch)
    response = client.get("/web/proxy", params={"url": "https://example.com/page"})
    assert response.status_code == 200
    body = response.text
    assert body.count("<base") == 1
    assert '<base href="https://example.com/final/page">' in body
    assert "http-equiv" not in body.lower()
    assert "window.__PAGEGLYPH__" in body
    assert "pg-ready" in body
    assert "sandbox allow-scripts" in response.headers["content-security-policy"]
    assert "x-frame-options" not in response.headers


def test_web_proxy_returns_an_error_page_for_upstream_failure(client, monkeypatch):
    from pageglyph.api import web
    from pageglyph.core.netguard import FetchError

    async def fake_fetch(url, settings):
        raise FetchError("the URL did not return an HTML page", 415)

    monkeypatch.setattr(web, "fetch_html", fake_fetch)
    response = client.get("/web/proxy", params={"url": "https://example.com/x"})
    assert response.status_code == 415
    assert "could not be loaded" in response.text


def test_web_proxy_rejects_private_addresses_by_default(client):
    response = client.get("/web/proxy", params={"url": "http://127.0.0.1/secret"})
    assert response.status_code == 403
    assert "private" in response.text.lower()


def test_web_proxy_rejects_non_http_scheme(client):
    response = client.get("/web/proxy", params={"url": "file:///etc/passwd"})
    assert response.status_code == 400


def test_web_lab_shell_and_assets(client):
    response = client.get("/web/lab")
    assert response.status_code == 200
    assert "Browser OCR lab" in response.text
    assert "/web/lab/lab.js" in response.text
    script = client.get("/web/lab/lab-core.js")
    assert script.status_code == 200
    assert "chooseBackend" in script.text


def test_web_lab_config(client):
    body = client.get("/web/lab/config").json()
    assert isinstance(body["available"], bool)


def test_web_lab_asset_rejects_traversal(client):
    response = client.get("/web/lab/%2e%2e%2fbrowser.js")
    assert response.status_code == 404


def test_parse_mangadex_chapter():
    from pageglyph.api.web import parse_mangadex_chapter

    chapter = "11111111-1111-4111-8111-111111111111"
    assert parse_mangadex_chapter(chapter) == chapter
    assert parse_mangadex_chapter(f"https://mangadex.org/chapter/{chapter}") == chapter
    assert parse_mangadex_chapter(f"https://example.com/chapter/{chapter}") is None
    assert parse_mangadex_chapter("not a chapter") is None


def test_manga_chapter_strips_private_fields(client, monkeypatch):
    from pageglyph.api import web

    async def fake_chapter(chapter_id, *, force=False):
        return {
            "chapterId": chapter_id,
            "title": "Example",
            "chapter": "1",
            "pageCount": 2,
            "pages": [{"index": 0, "filename": "1.png"}],
            "_baseUrl": "https://cdn.example",
            "_hash": "secret",
        }

    monkeypatch.setattr(web, "fetch_mangadex_chapter", fake_chapter)
    response = client.get("/web/manga/mangadex/chapter/11111111-1111-4111-8111-111111111111")
    assert response.status_code == 200
    body = response.json()
    assert body["title"] == "Example"
    assert "_baseUrl" not in body
    assert "_hash" not in body


def test_manga_page_returns_translated_image(client, monkeypatch, sample_image):
    from pageglyph.api import web

    async def fake_image(chapter_id, page, settings, *, force=False):
        return sample_image, "image/png"

    monkeypatch.setattr(web, "fetch_mangadex_image", fake_image)
    response = client.get(
        "/web/manga/mangadex/page/11111111-1111-4111-8111-111111111111/0",
        params={"sourceLang": "ja", "targetLang": "en"},
    )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("image/")
    assert response.headers["x-pageglyph-meta"]
    assert response.headers["x-pageglyph-engine"] == "fake"


def test_sniff_image_type():
    from pageglyph.image.io import sniff_image_type

    assert sniff_image_type(b"\x89PNG\r\n\x1a\nrest") == "image/png"
    assert sniff_image_type(b"\xff\xd8\xffrest") == "image/jpeg"
    assert sniff_image_type(b"GIF89arest") == "image/gif"
    assert sniff_image_type(b"RIFF0000WEBPrest") == "image/webp"
    assert sniff_image_type(b"BMrest") == "image/bmp"
    assert sniff_image_type(b"II*\x00rest") == "image/tiff"
    assert sniff_image_type(b"<html>") is None


def test_manga_neighbors_skips_external_and_empty_chapters(client, monkeypatch):
    from pageglyph.api import web

    manga_id = "11111111-1111-4111-8111-111111111111"

    async def fake_chapter(chapter_id, *, force=False):
        return {
            "chapterId": chapter_id,
            "translatedLanguage": "en",
            "_mangaId": manga_id,
            "pages": [],
        }

    async def fake_json(path):
        assert f"/manga/{manga_id}/feed" in path
        return {
            "data": [
                {"id": "a", "attributes": {"chapter": "1", "pages": 10}},
                {"id": "b", "attributes": {"chapter": "2", "pages": 11}},
                {"id": "c", "attributes": {"chapter": "3", "pages": 0}},
                {"id": "d", "attributes": {"chapter": "4", "pages": 12, "externalUrl": "x"}},
            ]
        }

    monkeypatch.setattr(web, "fetch_mangadex_chapter", fake_chapter)
    monkeypatch.setattr(web, "_mangadex_json", fake_json)
    web._NEIGHBOR_CACHE.clear()
    web._FEED_CACHE.clear()
    response = client.get("/web/manga/mangadex/chapter/b/neighbors")
    assert response.status_code == 200
    body = response.json()
    assert body["previous"]["id"] == "a"
    assert body["next"] is None


def test_manga_cache_is_bounded():
    from pageglyph.api import web

    web._MANGA_CACHE.clear()
    for index in range(300):
        web._cache_store(web._MANGA_CACHE, f"id-{index}", {"index": index})
    assert len(web._MANGA_CACHE) == 256
    web._MANGA_CACHE.clear()


def test_mangadex_redirects_are_validated(monkeypatch):
    from pageglyph.api import web
    from pageglyph.core.netguard import FetchError

    class FakeResponse:
        status_code = 302
        is_redirect = True

        def __init__(self):
            self.headers = {"location": "http://127.0.0.1/secret"}

        def json(self):
            return {}

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def get(self, url, headers=None):
            return FakeResponse()

    def fake_validate(url, **kwargs):
        if "127.0.0.1" in url:
            raise FetchError("private", 403)
        return url

    monkeypatch.setattr(web.httpx, "AsyncClient", FakeClient)
    monkeypatch.setattr(web, "validate_public_url", fake_validate)
    with pytest.raises(FetchError) as caught:
        asyncio.run(web._mangadex_json("/at-home/server/example"))
    assert caught.value.status == 403


def test_decode_html_prefers_meta_charset():
    from pageglyph.api.web import _decode_html

    raw = '<meta charset="shift_jis"><p>日本語</p>'.encode("shift_jis")
    assert "日本語" in _decode_html(raw)
    assert "日本語" in _decode_html(raw, "utf-8")


def test_web_session_sets_httponly_cookie(client, settings):
    from pydantic import SecretStr

    settings.server.api_token = SecretStr("secret-token")
    response = client.post("/web/session", json={"token": "secret-token"})
    assert response.status_code == 200
    cookie = response.headers.get("set-cookie", "").lower()
    assert "pageglyph_web=" in cookie
    assert "httponly" in cookie
    assert client.post("/web/session", json={"token": "wrong"}).status_code == 401


def test_parse_mangadex_manga():
    from pageglyph.api.web import parse_mangadex_manga

    manga = "11111111-1111-4111-8111-111111111111"
    assert parse_mangadex_manga(f"https://mangadex.org/title/{manga}") == manga
    assert parse_mangadex_manga(f"https://example.com/title/{manga}") is None
    assert parse_mangadex_manga(f"https://mangadex.org/chapter/{manga}") is None


def test_manga_feed_paginates(monkeypatch):
    from pageglyph.api import web

    manga = "11111111-1111-4111-8111-111111111111"
    calls = []

    async def fake_json(path):
        calls.append(path)
        offset = 500 if "offset=500" in path else 0
        count = 1 if offset else 500
        data = []
        for index in range(count):
            item = {
                "id": f"{offset + index}",
                "attributes": {"chapter": str(offset + index + 1), "pages": 1},
            }
            if offset == 0 and index == 0:
                item["relationships"] = [
                    {"type": "scanlation_group", "attributes": {"name": "Group A"}}
                ]
            data.append(item)
        return {"data": data}

    monkeypatch.setattr(web, "_mangadex_json", fake_json)
    web._FEED_CACHE.clear()
    entries = asyncio.run(web.fetch_mangadex_feed(manga, "en"))
    assert len(entries) == 501
    assert entries[0]["group"] == "Group A"
    assert len(calls) == 2
    web._FEED_CACHE.clear()


def test_manga_title_endpoint(client, monkeypatch):
    from pageglyph.api import web

    manga = "11111111-1111-4111-8111-111111111111"

    async def fake_manga(manga_id, language="en"):
        return {
            "mangaId": manga_id,
            "title": "Example",
            "languages": ["en"],
            "language": language,
            "chapterCount": 1,
            "chapters": [{"id": "c", "chapter": "1", "pages": 10}],
        }

    monkeypatch.setattr(web, "fetch_mangadex_manga", fake_manga)
    response = client.get(f"/web/manga/mangadex/manga/{manga}?lang=en")
    assert response.status_code == 200
    body = response.json()
    assert body["title"] == "Example"
    assert body["chapterCount"] == 1
