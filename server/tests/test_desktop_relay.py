from __future__ import annotations

import asyncio
import base64
import json
import threading

import pytest
from starlette.websockets import WebSocketDisconnect

from pageglyph.api.desktop_relay import DesktopRelayHub


class FakeSocket:
    def __init__(self) -> None:
        self.sent: list[str] = []
        self.closed = False

    async def send_text(self, text: str) -> None:
        self.sent.append(text)

    async def close(self, code: int = 1000) -> None:
        self.closed = True


def test_hub_dispatch_translate_frame_and_completion():
    async def scenario():
        hub = DesktopRelayHub()
        fake = FakeSocket()
        instance = hub.connect(fake)
        await hub.register(instance, "default", "")
        assert hub.list_entries() == [
            {"name": instance.id, "displayName": "default", "running": False}
        ]

        reservation = hub.reserve("default", "")
        assert reservation is not None
        task = asyncio.create_task(
            hub.dispatch(
                reservation,
                "Translate",
                ["src", "ja", "en", "true", "", "", "", "manga"],
                timeout=2,
            )
        )
        await asyncio.sleep(0.05)
        frame = json.loads(fake.sent[0])
        assert frame == {
            "etype": "runFunction",
            "prop": "Translate",
            "value": ["src", "ja", "en", "true", "", "", "", "manga"],
        }
        assert hub.complete(instance, {"success": True, "imgMap": {"boxes": []}})
        result = await task
        assert result == {"success": True, "imgMap": {"boxes": []}}
        # Busy flag is released after completion.
        assert hub.reserve("default", "") is not None

    asyncio.run(scenario())


def test_hub_duplicate_registration_closes_old_connection():
    async def scenario():
        hub = DesktopRelayHub()
        first, second = FakeSocket(), FakeSocket()
        first_instance = hub.connect(first)
        second_instance = hub.connect(second)
        await hub.register(first_instance, "dup", "")
        await hub.register(second_instance, "dup", "")
        assert first.closed is True
        assert [entry["name"] for entry in hub.list_entries()] == [second_instance.id]

    asyncio.run(scenario())


def test_hub_reserve_password_and_busy_fallback():
    async def scenario():
        hub = DesktopRelayHub()
        locked = hub.connect(FakeSocket())
        await hub.register(locked, "locked", "secret-pw")
        # Wrong password for an exact target: no dispatch.
        assert hub.reserve("locked", "wrong") is None
        reservation = hub.reserve("locked", "secret-pw")
        assert reservation is not None
        # Busy exact target with an empty password falls back to any idle instance.
        other = hub.connect(FakeSocket())
        await hub.register(other, "other", "")
        fallback = hub.reserve("locked", "")
        assert fallback is not None
        assert fallback.instance is other
        # Unknown non-default target with no password: no fallback.
        assert hub.reserve("missing", "") is None

    asyncio.run(scenario())


def test_hub_dispatch_timeout_and_disconnect_return_none():
    async def scenario():
        hub = DesktopRelayHub()
        fake = FakeSocket()
        instance = hub.connect(fake)
        await hub.register(instance, "default", "")
        reservation = hub.reserve("default", "")
        assert reservation is not None
        assert await hub.dispatch(reservation, "Translate", [], timeout=0.05) is None
        # Instance is usable again after the timeout.
        reservation = hub.reserve("default", "")
        assert reservation is not None
        task = asyncio.create_task(hub.dispatch(reservation, "Translate", [], timeout=2))
        await asyncio.sleep(0.05)
        hub.disconnect(instance)
        assert await task is None

    asyncio.run(scenario())


def _register(ws, name: str, password: str = "") -> None:
    ws.send_json(
        {
            "type": "event",
            "event": "set_name_and_password",
            "params": {"name": name, "password": password},
        }
    )
    # Synchronise: the heartbeat is processed after registration.
    ws.send_json({"type": "event", "event": "keep_alive", "params": {}})
    assert ws.receive_json() == {
        "etype": "runFunction",
        "prop": "heartbeatReceived",
        "value": None,
    }


def test_websocket_registration_list_and_running(client):
    with client.websocket_connect("/imagetrans") as ws:
        _register(ws, "wave1desk")
        ws.send_json({"type": "event", "event": "set_running", "params": {"running": True}})
        instances = client.get("/list").json()
        assert instances[0]["name"] == "pageglyph"
        entry = next(i for i in instances if i["displayName"] == "wave1desk")
        assert entry["running"] is True


def test_websocket_duplicate_display_name_closes_first(client):
    with client.websocket_connect("/imagetrans") as first:
        _register(first, "dupdesk")
        with client.websocket_connect("/imagetrans") as second:
            _register(second, "dupdesk")
            with pytest.raises(WebSocketDisconnect):
                first.receive_json()


def _post_in_thread(client, path, data, holder):
    holder["response"] = client.post(path, data=data)


def test_translate_relayed_to_desktop(client, sample_data_uri, sample_image, tmp_path):
    output = tmp_path / "translated.jpg"
    output.write_bytes(sample_image)
    img_map = {
        "boxes": [
            {
                "text": "こんにちは",
                "target": "Hello",
                "geometry": {"X": 1, "Y": 2, "width": 30, "height": 40},
            }
        ]
    }
    with client.websocket_connect("/imagetrans") as ws:
        _register(ws, "default")
        holder: dict = {}
        thread = threading.Thread(
            target=_post_in_thread,
            args=(
                client,
                "/translate",
                {
                    "src": sample_data_uri,
                    "sourceLang": "ja",
                    "targetLang": "en",
                    "displayName": "default",
                    "template": "manga",
                },
                holder,
            ),
        )
        thread.start()
        frame = ws.receive_json()
        assert frame["etype"] == "runFunction"
        assert frame["prop"] == "Translate"
        assert len(frame["value"]) == 8
        assert frame["value"][1:3] == ["ja", "en"]
        assert frame["value"][7] == "manga"
        ws.send_json(
            {
                "type": "event",
                "event": "set_translated",
                "params": {"success": True, "output": str(output), "imgMap": img_map},
            }
        )
        thread.join(timeout=15)
        assert not thread.is_alive()
    body = holder["response"].json()
    assert body["success"] is True
    assert base64.b64decode(body["img"]) == sample_image
    assert body["imgMap"]["boxes"][0]["target"] == "Hello"


def test_translate_region_relayed_to_desktop(client, sample_data_uri):
    region_map = {"source": "こんにちは", "target": [{"engine": "desktop", "text": "Hello"}]}
    with client.websocket_connect("/imagetrans") as ws:
        _register(ws, "default")
        holder: dict = {}
        thread = threading.Thread(
            target=_post_in_thread,
            args=(
                client,
                "/translateRegion",
                {
                    "base64": sample_data_uri,
                    "sourceLang": "ja",
                    "targetLang": "en",
                    "displayName": "default",
                },
                holder,
            ),
        )
        thread.start()
        frame = ws.receive_json()
        assert frame["prop"] == "TranslateRegion"
        assert len(frame["value"]) == 3
        assert frame["value"][1:3] == ["ja", "en"]
        ws.send_json(
            {
                "type": "event",
                "event": "set_translated",
                "params": {"success": True, "regionMap": region_map},
            }
        )
        thread.join(timeout=15)
        assert not thread.is_alive()
    body = holder["response"].json()
    assert body == {"success": True, "regionMap": region_map}
