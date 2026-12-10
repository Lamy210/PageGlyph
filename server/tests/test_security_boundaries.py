from __future__ import annotations

import pytest
from pydantic import SecretStr

from pageglyph.core.netguard import FetchError, validate_peer, validate_public_url


def _resolver(address: str):
    def resolve(*args, **kwargs):
        return [(2, 1, 6, "", (address, 443))]

    return resolve


def test_public_url_rejects_private_resolution(monkeypatch):
    import pageglyph.core.netguard as netguard

    monkeypatch.setattr(netguard.socket, "getaddrinfo", _resolver("10.0.0.5"))

    try:
        validate_public_url("https://example.test/image.png")
    except FetchError as exc:
        assert exc.status == 403
    else:
        raise AssertionError("private resolution was accepted")


def test_public_url_accepts_public_resolution(monkeypatch):
    import pageglyph.core.netguard as netguard

    monkeypatch.setattr(netguard.socket, "getaddrinfo", _resolver("93.184.216.34"))

    assert validate_public_url("https://example.test/image.png")


def test_public_url_rejects_non_http_scheme():
    try:
        validate_public_url("file:///etc/passwd")
    except FetchError:
        pass
    else:
        raise AssertionError("file scheme was accepted")


def test_public_url_private_opt_in(monkeypatch):
    import pageglyph.core.netguard as netguard

    monkeypatch.setattr(netguard.socket, "getaddrinfo", _resolver("127.0.0.1"))

    assert validate_public_url("http://127.0.0.1/a.png", allow_private=True)


class FakeStream:
    def __init__(self, address: tuple[str, int]) -> None:
        self.address = address

    def get_extra_info(self, name: str):
        return self.address if name == "server_addr" else None


def test_admin_rejects_untrusted_host(client):
    response = client.get("/api/v1/config", headers={"host": "rebind.example"})

    assert response.status_code == 403


def test_admin_rejects_cross_origin_browser_request(client):
    response = client.get("/api/v1/config", headers={"origin": "https://evil.example"})

    assert response.status_code == 403


def test_admin_rejects_null_origin(client):
    response = client.get("/api/v1/config", headers={"origin": "null"})

    assert response.status_code == 403


def test_admin_allows_loopback_origin(client):
    response = client.get("/api/v1/config", headers={"origin": "http://127.0.0.1:51042"})

    assert response.status_code == 200


def test_admin_allows_configured_host(client, settings):
    settings.server.allowed_hosts = ["app.local"]

    response = client.get("/api/v1/config", headers={"host": "app.local"})

    assert response.status_code == 200


def test_admin_allows_configured_origin(client, settings):
    settings.server.cors_origins = ["https://app.local"]

    response = client.get("/api/v1/config", headers={"origin": "https://app.local"})

    assert response.status_code == 200


def test_cache_clear_cross_origin_is_rejected(client, pipeline):
    before = pipeline.cache.stats()

    response = client.post("/api/v1/cache/clear", headers={"origin": "https://evil.example"})

    assert response.status_code == 403
    assert pipeline.cache.stats() == before


def test_compatibility_endpoint_keeps_extension_origin(client):
    response = client.post(
        "/api/v1/translate/text",
        headers={"origin": "chrome-extension://abcdefghijklmnop"},
        json={"texts": ["hello"], "sourceLang": "en", "targetLang": "ja"},
    )

    assert response.status_code == 200


def test_token_set_keeps_loopback_admin_working(client, settings):
    settings.server.api_token = SecretStr("local-token")

    assert client.get("/api/v1/config").status_code == 200


def test_public_server_requires_token_even_from_loopback(client, settings):
    settings.server.public = True
    settings.server.api_token = SecretStr("public-token")

    assert client.get("/api/v1/config").status_code == 401
    assert (
        client.get("/api/v1/config", headers={"authorization": "Bearer public-token"}).status_code
        == 200
    )
    # Compatibility endpoints follow the same public-mode rule.
    assert (
        client.post(
            "/api/v1/translate/text",
            json={"texts": ["hello"], "sourceLang": "en", "targetLang": "ja"},
        ).status_code
        == 401
    )


def test_peer_validation_blocks_private_address():
    with pytest.raises(FetchError):
        validate_peer({"network_stream": FakeStream(("127.0.0.1", 80))})


def test_blocked_address_includes_cgnat_and_metadata():
    from pageglyph.core.netguard import blocked_address

    assert blocked_address("100.64.0.1") is True
    assert blocked_address("100.100.100.200") is True
    assert blocked_address("93.184.216.34") is False


def test_peer_validation_blocks_private_ipv6():
    with pytest.raises(FetchError):
        validate_peer({"network_stream": FakeStream(("::1", 443))})


def test_peer_validation_allows_public_address():
    validate_peer({"network_stream": FakeStream(("93.184.216.34", 443))})


def test_peer_validation_allows_private_when_opted_in():
    validate_peer({"network_stream": FakeStream(("127.0.0.1", 80))}, allow_private=True)


def test_pinned_backend_rejects_private_resolution(monkeypatch):
    import asyncio

    import pageglyph.core.netguard as netguard

    monkeypatch.setattr(netguard.socket, "getaddrinfo", _resolver("10.0.0.5"))
    backend = netguard.PinnedBackend(allow_private=False)

    with pytest.raises(netguard._BlockedPeerError):
        asyncio.run(backend.connect_tcp("example.test", 443))


def test_pinned_backend_dials_validated_ip(monkeypatch):
    import asyncio

    import pageglyph.core.netguard as netguard

    monkeypatch.setattr(netguard.socket, "getaddrinfo", _resolver("93.184.216.34"))
    dialed = []

    async def fake_connect(self, host, port, timeout=None, local_address=None, socket_options=None):
        dialed.append(host)
        return object()

    monkeypatch.setattr(netguard.httpcore.AnyIOBackend, "connect_tcp", fake_connect)
    backend = netguard.PinnedBackend(allow_private=False)

    asyncio.run(backend.connect_tcp("example.test", 443))

    assert dialed == ["93.184.216.34"]


def test_pinned_backend_rejects_rebinding_second_resolution(monkeypatch):
    import asyncio

    import pageglyph.core.netguard as netguard

    calls = {"count": 0}

    def flaky_resolver(*args, **kwargs):
        calls["count"] += 1
        address = "93.184.216.34" if calls["count"] == 1 else "192.168.1.1"
        return [(2, 1, 6, "", (address, 443))]

    monkeypatch.setattr(netguard.socket, "getaddrinfo", flaky_resolver)
    assert netguard.validate_public_url("https://example.test/")

    backend = netguard.PinnedBackend(allow_private=False)
    with pytest.raises(netguard._BlockedPeerError):
        asyncio.run(backend.connect_tcp("example.test", 443))


def test_blocked_address_unwraps_nat64_and_multicast():
    from pageglyph.core.netguard import blocked_address

    assert blocked_address("64:ff9b::127.0.0.1") is True
    assert blocked_address("64:ff9b::93.184.216.34") is False
    assert blocked_address("224.0.0.1") is True
    assert blocked_address("ff02::1") is True


def test_invalid_port_is_fetch_error_400():
    from pageglyph.core.netguard import FetchError as _FetchError
    from pageglyph.core.netguard import validate_public_url as _validate

    try:
        _validate("http://example.test:99999/x.png", allow_private=True)
    except _FetchError as exc:
        assert exc.status == 400
    else:
        raise AssertionError("invalid port was accepted")


def test_peer_validation_tolerates_missing_transport_info():
    validate_peer({})
