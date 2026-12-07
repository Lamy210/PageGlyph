from __future__ import annotations

import base64
import json


def test_version_and_list(client):
    assert client.get("/version").text == "2.2.0"
    instances = client.get("/list").json()
    assert instances[0]["displayName"] == "default"
    assert instances[0]["name"] == "pageglyph"


def test_translate_full_image(client, sample_data_uri):
    response = client.post(
        "/translate",
        data={"src": sample_data_uri, "sourceLang": "ja", "targetLang": "en"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert body["img"]
    assert base64.b64decode(body["img"])[:2] == b"\xff\xd8"  # JPEG
    boxes = body["imgMap"]["boxes"]
    assert boxes
    assert boxes[0]["target"]
    assert set(boxes[0]["geometry"]) == {"X", "Y", "width", "height"}
    assert response.headers["access-control-allow-origin"] == "*"
    assert response.headers["access-control-allow-private-network"] == "true"


def test_translate_without_image(client, sample_data_uri):
    body = client.post(
        "/translate",
        data={
            "src": sample_data_uri,
            "sourceLang": "ja",
            "targetLang": "en",
            "withoutImage": "true",
        },
    ).json()
    assert body["success"] is True
    assert "img" not in body
    assert body["imgMap"]["boxes"]


def test_translate_html_and_jsonp(client, sample_data_uri):
    html = client.post(
        "/translate",
        data={
            "src": sample_data_uri,
            "sourceLang": "ja",
            "targetLang": "en",
            "type": "html",
        },
    )
    assert html.headers["content-type"].startswith("text/html")
    assert html.text.startswith('<img src="data:image/jpeg;base64,')

    jsonp = client.post(
        "/translate",
        data={
            "src": sample_data_uri,
            "sourceLang": "ja",
            "targetLang": "en",
            "callback": "cb",
            "withoutImage": "true",
        },
    )
    assert jsonp.headers["content-type"].startswith("text/html")
    assert jsonp.text.startswith("cb(")
    assert jsonp.text.endswith(")")
    payload = json.loads(jsonp.text[3:-1])
    assert payload["success"] is True


def test_translate_missing_src(client):
    response = client.post("/translate", data={})
    assert response.status_code == 200
    assert "missing src" in response.text


def test_translate_region(client, sample_data_uri):
    response = client.post(
        "/translateRegion",
        data={"base64": sample_data_uri, "sourceLang": "ja", "targetLang": "en"},
    )
    body = response.json()
    assert body["success"] is True
    assert body["regionMap"]["source"]
    assert body["regionMap"]["target"][0]["text"]


def test_cors_preflight(client):
    response = client.options(
        "/translate",
        headers={
            "Origin": "https://example.com",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert response.status_code in {200, 204}
    assert response.headers["access-control-allow-origin"] == "*"


def test_compatibility_pages(client):
    assert client.get("/settings").status_code == 200
    assert "PageGlyph" in client.get("/translator").text
    assert client.get("/scantranslator").status_code == 200
    assert client.get("/index").status_code in {200, 307}
