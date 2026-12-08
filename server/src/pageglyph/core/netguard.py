"""Outbound URL validation shared by the image fetcher and the web proxy."""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlparse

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
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def validate_public_url(
    url: str,
    *,
    allow_private: bool = False,
    schemes: tuple[str, ...] = DEFAULT_SCHEMES,
) -> str:
    """Reject unsupported schemes and private-network hosts (SSRF guard).

    DNS is resolved for validation; the HTTP client resolves again when it
    connects, so a narrow rebinding window remains.  Private addresses are
    blocked by default and only reachable with an explicit opt-in.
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
