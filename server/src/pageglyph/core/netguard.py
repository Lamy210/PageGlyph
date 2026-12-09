"""Outbound URL validation shared by the image fetcher and the web proxy."""

from __future__ import annotations

import ipaddress
import logging
import socket
from collections.abc import Mapping
from typing import Any
from urllib.parse import urlparse

log = logging.getLogger(__name__)

DEFAULT_SCHEMES = ("http", "https")
BLOCKED_MESSAGE = "URL resolves to a private address"


class FetchError(Exception):
    """A user-facing failure while fetching a remote resource."""

    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


def blocked_address(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address.split("%", 1)[0])
    except ValueError:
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
    if allow_private:
        return url
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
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
