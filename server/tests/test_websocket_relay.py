"""Tests for the ImageTrans Desktop WebSocket relay."""

from __future__ import annotations


def test_ws_requires_registration(client):
    """Calling Translate before set_name_and_password returns an error."""
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"function": "Translate", "params": ["data:image/png;base64,abc"]})
        resp = ws.receive_json()
        assert resp["success"] is False
        assert "set_name_and_password" in resp["message"]


def test_ws_register_and_translate(client, sample_data_uri):
    """A registered client can call Translate and get a result."""
    with client.websocket_connect("/ws") as ws:
        # Register
        ws.send_json({"function": "set_name_and_password", "params": ["testclient", ""]})
        resp = ws.receive_json()
        assert resp["success"] is True
        assert resp["message"] == "registered"

        # Translate
        ws.send_json({"function": "Translate", "params": [sample_data_uri, "ja", "en"]})
        resp = ws.receive_json()
        assert resp["success"] is True
        assert "result" in resp
        assert resp["result"]["img"]
        assert resp["result"]["imgMap"]["boxes"]


def test_ws_translate_region(client, sample_data_uri):
    """TranslateRegion works after registration."""
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"function": "set_name_and_password", "params": ["testclient", ""]})
        ws.receive_json()  # consume registration response

        ws.send_json({"function": "TranslateRegion", "params": [sample_data_uri, "ja", "en"]})
        resp = ws.receive_json()
        assert resp["success"] is True
        assert "regionMap" in resp["result"]
        assert resp["result"]["regionMap"]["source"]


def test_ws_invalid_json(client):
    """Non-JSON messages get an error response."""
    with client.websocket_connect("/ws") as ws:
        ws.send_text("not json at all")
        resp = ws.receive_json()
        assert resp["success"] is False
        assert "invalid JSON" in resp["message"]


def test_ws_unknown_function(client):
    """Unknown function names return an error after registration."""
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"function": "set_name_and_password", "params": ["testclient", ""]})
        ws.receive_json()

        ws.send_json({"function": "DoSomethingElse", "params": []})
        resp = ws.receive_json()
        assert resp["success"] is False
        assert "unknown function" in resp["message"]


def test_ws_translate_missing_params(client):
    """Translate with empty params returns an error."""
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"function": "set_name_and_password", "params": ["testclient", ""]})
        ws.receive_json()

        ws.send_json({"function": "Translate", "params": []})
        resp = ws.receive_json()
        assert resp["success"] is False
        assert "missing" in resp["message"].lower()


def test_ws_translate_bad_image(client):
    """Translate with invalid image data returns an error."""
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"function": "set_name_and_password", "params": ["testclient", ""]})
        ws.receive_json()

        ws.send_json({"function": "Translate", "params": ["not-a-valid-image"]})
        resp = ws.receive_json()
        assert resp["success"] is False


def test_ws_params_as_single_value(client, sample_data_uri):
    """Params sent as a single string (not array) are wrapped automatically."""
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"function": "set_name_and_password", "params": ["testclient", ""]})
        ws.receive_json()

        # Send params as a single string instead of a list
        ws.send_json({"function": "Translate", "params": sample_data_uri})
        resp = ws.receive_json()
        # Should not crash — it wraps into [sample_data_uri]
        # Will succeed or fail based on image validity, but no server error
        assert "success" in resp
