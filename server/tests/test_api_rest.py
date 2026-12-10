from __future__ import annotations

from starlette.testclient import TestClient

from pageglyph.app import create_app


def test_health(client):
    body = client.get("/api/v1/health").json()
    assert body["status"] == "ok"
    assert body["ocr"] == "fake-ocr"
    assert body["translation"] == "fake"


def test_config_redacts_secrets(client, settings):
    from pydantic import SecretStr

    settings.server.api_token = SecretStr("super-secret-token")
    body = client.get("/api/v1/config").json()
    assert body["server"]["token_required"] is True
    assert "super-secret-token" not in str(body)


def test_translate_text(client, fake_translator):
    response = client.post(
        "/api/v1/translate/text",
        json={
            "texts": ["こんにちは世界", "二行目のテキスト"],
            "sourceLang": "ja",
            "targetLang": "en",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["translations"] == ["Hello, world", "Second line of text"]
    assert body["engine"] == "fake"
    assert fake_translator.calls


def test_translate_image_native(client, sample_image):
    response = client.post(
        "/api/v1/translate/image",
        files={"image": ("test.png", sample_image, "image/png")},
        data={"sourceLang": "ja", "targetLang": "en"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert body["image"]
    assert body["mediaType"] == "image/jpeg"
    assert body["imgMap"]["boxes"]


def test_translate_image_rejects_unknown_format(client, sample_image):
    response = client.post(
        "/api/v1/translate/image",
        files={"image": ("test.png", sample_image, "image/png")},
        data={"sourceLang": "ja", "targetLang": "en", "format": "svg"},
    )

    assert response.status_code == 400


def test_status_uses_persisted_page_stats(client, sample_image):
    response = client.post(
        "/api/v1/translate/image",
        files={"image": ("test.png", sample_image, "image/png")},
        data={"sourceLang": "ja", "targetLang": "en"},
    )
    assert response.status_code == 200
    stats = client.get("/api/v1/status").json()["pageStats"]
    assert stats["samples"] >= 1
    assert stats["pages"] >= 1


def test_model_catalog(client):
    body = client.get("/api/v1/models").json()
    by_alias = {model["alias"]: model for model in body["models"]}

    assert "hymt3-1.8b" in by_alias
    assert by_alias["hymt3-1.8b"]["status"] == "approved"
    assert by_alias["hymt3-1.8b"]["languages"]
    assert all("licence" in model and "status" in model for model in body["models"])
    assert "installed" in body


def test_request_body_limit_rejects_oversized_payload(settings, pipeline):
    settings.server.max_upload_mb = 1
    app = create_app(settings, pipeline)
    with TestClient(app) as limited:
        response = limited.post(
            "/api/v1/translate/text",
            content=b"x" * (4 * 1024 * 1024),
            headers={"content-type": "application/json"},
        )

    assert response.status_code == 413
    assert response.json()["error"]["type"] == "too_large"


def test_chunked_body_limit_returns_413(settings, pipeline):
    settings.server.max_upload_mb = 1
    app = create_app(settings, pipeline)

    def chunks():
        yield b"x" * (2 * 1024 * 1024)
        yield b"x" * (2 * 1024 * 1024)

    with TestClient(app) as limited:
        response = limited.post(
            "/api/v1/translate/text",
            content=chunks(),
            headers={"content-type": "application/json"},
        )

    assert response.status_code == 413


def test_openai_models(client):
    body = client.get("/v1/models").json()
    assert body["object"] == "list"
    assert body["data"][0]["id"] == "fake-1"


def test_openai_chat(client):
    body = client.post(
        "/v1/chat/completions",
        json={
            "model": "fake-1",
            "messages": [{"role": "user", "content": "Translate: hello"}],
        },
    ).json()
    assert body["object"] == "chat.completion"
    assert body["choices"][0]["message"]["content"] == "chat:Translate: hello"
    assert body["usage"]["total_tokens"] >= 1


def test_openai_chat_stream(client):
    with client.stream(
        "POST",
        "/v1/chat/completions",
        json={
            "model": "fake-1",
            "stream": True,
            "messages": [{"role": "user", "content": "hi"}],
        },
    ) as response:
        text = "".join(response.iter_text())
    assert "data: " in text
    assert "[DONE]" in text


def test_openai_translate(client):
    body = client.post(
        "/v1/translate",
        json={"texts": ["こんにちは世界"], "sourceLang": "ja", "targetLang": "en"},
    ).json()
    assert body["translations"] == ["Hello, world"]


def test_cache_stats(client):
    body = client.get("/api/v1/cache/stats").json()
    assert body["enabled"] is True


def test_diagnostics_image_returns_ocr_and_timings(client, sample_image):
    response = client.post(
        "/api/v1/diagnostics/image",
        files={"image": ("test.png", sample_image, "image/png")},
        data={"sourceLang": "ja", "targetLang": "en", "translate": "true", "annotate": "true"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert body["ocr"]
    assert body["groups"]
    assert body["timings"]["ocr_ms"] >= 0
    assert body["annotated"]
    assert body["engine"] == "fake"


def test_diagnostics_ocr_only(client, sample_image):
    response = client.post(
        "/api/v1/diagnostics/image",
        files={"image": ("test.png", sample_image, "image/png")},
        data={"sourceLang": "ja", "translate": "false"},
    )
    body = response.json()
    assert body["success"] is True
    assert body["ocr"]
    assert body["groups"]
    assert body["timings"]["translate_ms"] == 0.0


def test_fetch_image_rejects_non_http(client):
    response = client.post("/api/v1/fetch-image", json={"url": "file:///etc/passwd"})
    assert response.status_code == 400
    assert "http" in response.json()["error"]["message"]


def test_fetch_image_rejects_private_addresses(client):
    for url in ("http://127.0.0.1/secret.png", "http://[::1]/secret.png"):
        response = client.post("/api/v1/fetch-image", json={"url": url})
        assert response.status_code == 403, url


def test_blocked_address_covers_private_ranges():
    from pageglyph.api.rest import _blocked_address

    assert _blocked_address("127.0.0.1")
    assert _blocked_address("10.1.2.3")
    assert _blocked_address("192.168.1.1")
    assert _blocked_address("169.254.169.254")
    assert _blocked_address("::1")
    assert not _blocked_address("93.184.216.34")


def test_fetch_image_returns_data_url(client, monkeypatch):
    from pageglyph.api import rest

    monkeypatch.setattr(rest, "validate_image_url", lambda url, allow_private=False: url)

    async def fake_download(url, settings, *, referer=""):
        return b"\x89PNG\r\n", "image/png"

    monkeypatch.setattr(rest, "_download_image", fake_download)
    response = client.post("/api/v1/fetch-image", json={"url": "https://example.com/a.png"})
    assert response.status_code == 200
    body = response.json()
    assert body["mediaType"] == "image/png"
    assert body["dataUrl"].startswith("data:image/png;base64,")
