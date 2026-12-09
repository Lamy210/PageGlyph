from __future__ import annotations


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


def test_sniff_image_type():
    from pageglyph.image.io import sniff_image_type

    assert sniff_image_type(b"\x89PNG\r\n\x1a\nrest") == "image/png"
    assert sniff_image_type(b"\xff\xd8\xffrest") == "image/jpeg"
    assert sniff_image_type(b"GIF89arest") == "image/gif"
    assert sniff_image_type(b"RIFF0000WEBPrest") == "image/webp"
    assert sniff_image_type(b"BMrest") == "image/bmp"
    assert sniff_image_type(b"II*\x00rest") == "image/tiff"
    assert sniff_image_type(b"<html>") is None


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
