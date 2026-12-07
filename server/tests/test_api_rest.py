from __future__ import annotations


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
