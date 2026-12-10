"""Outbound URL validation shared by the image fetcher and the web proxy."""

from __future__ import annotations

import ipaddress
import logging
import socket
from collections.abc import Mapping
from typing import Any
from urllib.parse import urlparse

import anyio
import httpcore
import httpx

log = logging.getLogger(__name__)

DEFAULT_SCHEMES = ("http", "https")
BLOCKED_MESSAGE = "URL resolves to a private address"


class FetchError(Exception):
    """A user-facing failure while fetching a remote resource."""

    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


def blocked_address(address: str) -> bool:
    return _blocked_ip(_parse_ip(address))


def _parse_ip(address: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        return ipaddress.ip_address(address.split("%", 1)[0])
    except ValueError:
        return None


def _blocked_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address | None) -> bool:
    if ip is None:
        return True
    if isinstance(ip, ipaddress.IPv6Address):
        # Unwrap transition mechanisms that embed an IPv4 address.
        embedded = ip.ipv4_mapped or ip.sixtofour or ip.teredo
        if embedded is not None:
            return _blocked_ip(embedded[1] if isinstance(embedded, tuple) else embedded)
        if ip in ipaddress.ip_network("64:ff9b::/96"):
            return _blocked_ip(ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF))
    if ip.is_multicast:
        return True
    # ``is_global`` covers CGNAT (100.64.0.0/10, including cloud metadata
    # 100.100.100.200), documentation, reserved and other non-public ranges.
    return not ip.is_global


def validate_public_url(
    url: str,
    *,
    allow_private: bool = False,
    schemes: tuple[str, ...] = DEFAULT_SCHEMES,
) -> str:
    """Reject unsupported schemes and private-network hosts (SSRF guard).

    DNS is resolved for validation; the HTTP client resolves again when it
    connects.  ``validate_peer`` closes that rebinding window by checking the
    address actually connected to before any body is read.  Private addresses
    are blocked by default and only reachable with an explicit opt-in.
    """
    parsed = urlparse(url)
    if parsed.scheme not in schemes:
        raise FetchError(f"only {', '.join(schemes)} URLs are allowed")
    host = parsed.hostname
    if not host:
        raise FetchError("URL has no host")
    try:
        explicit_port = parsed.port
    except ValueError as exc:
        raise FetchError("invalid URL port", 400) from exc
    if allow_private:
        return url
    port = explicit_port or (443 if parsed.scheme == "https" else 80)
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise FetchError("host could not be resolved", 502) from exc
    addresses = {info[4][0] for info in infos}
    if not addresses:
        raise FetchError("host could not be resolved", 502)
    if any(blocked_address(address) for address in addresses):
        raise FetchError(BLOCKED_MESSAGE, 403)
    return url


def validate_peer(extensions: Mapping[str, Any], *, allow_private: bool = False) -> None:
    """Check the address actually connected to, before reading the body.

    ``httpx`` exposes the underlying network stream in the response
    extensions.  Validating its peer closes the DNS-rebinding window between
    ``validate_public_url`` and the real connection.  Transports that do not
    report a peer are left to the pre-connect check.
    """
    if allow_private:
        return
    stream = extensions.get("network_stream")
    get_extra_info = getattr(stream, "get_extra_info", None)
    if get_extra_info is None:
        return
    try:
        info = get_extra_info("server_addr")
    except Exception:  # transport-specific; never turn this into a crash
        return
    address = info[0] if isinstance(info, tuple) and info else info
    if isinstance(address, str) and address and blocked_address(address):
        raise FetchError(BLOCKED_MESSAGE, 403)


class _BlockedPeerError(httpcore.ConnectError):
    """The connect-time resolution produced a blocked address."""


def _resolve_validated(host: str, port: int, *, allow_private: bool) -> list[str]:
    """Resolve a host once, rejecting if any address is blocked.

    Raises _BlockedPeerError for blocked addresses and httpcore.ConnectError
    for resolution failures.
    """
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise httpcore.ConnectError(f"host could not be resolved: {exc}") from exc
    addresses = list(dict.fromkeys(info[4][0] for info in infos))
    if not addresses:
        raise httpcore.ConnectError("host could not be resolved")
    if not allow_private and any(blocked_address(address) for address in addresses):
        raise _BlockedPeerError(BLOCKED_MESSAGE)
    return addresses


class PinnedBackend(httpcore.AnyIOBackend):
    """Resolve+validate inside ``connect_tcp``, then dial the validated IP.

    The URL, Host header, TLS SNI/cert hostname and connection-pool origin all
    stay the original hostname; only the dialed address is pinned, so there is
    no second resolution for DNS rebinding to exploit.
    """

    def __init__(self, *, allow_private: bool = False) -> None:
        self._allow_private = allow_private

    async def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        if self._allow_private:
            return await super().connect_tcp(
                host,
                port,
                timeout=timeout,
                local_address=local_address,
                socket_options=socket_options,
            )
        addresses = await anyio.to_thread.run_sync(
            lambda: _resolve_validated(host, port, allow_private=False)
        )
        last_error: Exception | None = None
        for address in addresses:
            try:
                return await super().connect_tcp(
                    address,
                    port,
                    timeout=timeout,
                    local_address=local_address,
                    socket_options=socket_options,
                )
            except httpcore.ConnectError as exc:
                last_error = exc
        if last_error is not None:
            raise last_error
        raise httpcore.ConnectError("host could not be resolved")


class PinnedSyncBackend(httpcore.SyncBackend):
    """Synchronous twin of :class:`PinnedBackend`."""

    def __init__(self, *, allow_private: bool = False) -> None:
        self._allow_private = allow_private

    def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        if self._allow_private:
            return super().connect_tcp(
                host,
                port,
                timeout=timeout,
                local_address=local_address,
                socket_options=socket_options,
            )
        addresses = _resolve_validated(host, port, allow_private=False)
        last_error: Exception | None = None
        for address in addresses:
            try:
                return super().connect_tcp(
                    address,
                    port,
                    timeout=timeout,
                    local_address=local_address,
                    socket_options=socket_options,
                )
            except httpcore.ConnectError as exc:
                last_error = exc
        if last_error is not None:
            raise last_error
        raise httpcore.ConnectError("host could not be resolved")


class PinnedAsyncTransport(httpx.AsyncBaseTransport):
    """httpx transport whose connection pool dials only validated IPs."""

    def __init__(self, *, allow_private: bool = False, verify: object = True) -> None:
        try:
            from httpx._config import create_ssl_context

            ssl_context = create_ssl_context(verify=verify, cert=None, trust_env=False)  # type: ignore[arg-type]
        except Exception:  # pragma: no cover - httpx internals changed
            import ssl

            ssl_context = ssl.create_default_context()
        self._pool = httpcore.AsyncConnectionPool(
            ssl_context=ssl_context,
            max_connections=10,
            max_keepalive_connections=5,
            network_backend=PinnedBackend(allow_private=allow_private),
        )

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        from httpx._transports.default import (
            AsyncResponseStream,
            map_httpcore_exceptions,
        )

        core_request = httpcore.Request(
            method=request.method,
            url=httpcore.URL(
                scheme=request.url.raw_scheme,
                host=request.url.raw_host,
                port=request.url.port,
                target=request.url.raw_path,
            ),
            headers=request.headers.raw,
            content=request.stream,
            extensions=request.extensions,
        )

        async def _call() -> httpcore.Response:
            try:
                return await self._pool.handle_async_request(core_request)
            except _BlockedPeerError as exc:
                raise FetchError(BLOCKED_MESSAGE, 403) from exc

        with map_httpcore_exceptions():
            response = await _call()
        return httpx.Response(
            status_code=response.status,
            headers=response.headers,
            stream=AsyncResponseStream(response.stream),
            extensions=response.extensions,
        )

    async def aclose(self) -> None:
        await self._pool.aclose()


class PinnedHTTPTransport(httpx.HTTPTransport):
    """Synchronous transport pinned the same way (translator clients)."""

    def __init__(self, *, allow_private: bool = False, **kwargs: Any) -> None:
        kwargs.setdefault("trust_env", False)
        super().__init__(**kwargs)
        try:
            ssl_context = self._pool._ssl_context  # type: ignore[attr-defined]
            limits = kwargs.get("limits") or httpx.Limits()
            self._pool.aclose()
            self._pool = httpcore.ConnectionPool(
                ssl_context=ssl_context,
                max_connections=limits.max_connections,
                max_keepalive_connections=limits.max_keepalive_connections,
                keepalive_expiry=limits.keepalive_expiry,
                network_backend=PinnedSyncBackend(allow_private=allow_private),
            )
        except Exception:  # pragma: no cover - httpx internals changed
            log.debug("could not install pinned sync pool; using default pool", exc_info=True)

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        try:
            return super().handle_request(request)
        except httpx.ConnectError as exc:
            cause: BaseException | None = exc
            while cause is not None:
                if isinstance(cause, _BlockedPeerError):
                    raise FetchError(BLOCKED_MESSAGE, 403) from exc
                cause = cause.__cause__ or cause.__context__
            raise


def pinned_async_client(*, allow_private: bool, timeout: float) -> httpx.AsyncClient:
    """AsyncClient that resolves, validates and dials validated IPs only."""
    return httpx.AsyncClient(
        transport=PinnedAsyncTransport(allow_private=allow_private),
        timeout=timeout,
        follow_redirects=False,
        trust_env=False,
    )
