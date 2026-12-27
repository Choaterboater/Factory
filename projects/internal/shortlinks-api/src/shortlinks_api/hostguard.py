"""Reject HTTP/1.1 requests whose Host header is missing, repeated or malformed.

RFC 9112 section 3.2: a server MUST respond with 400 to any HTTP/1.1 request that lacks a Host
header, contains more than one, or contains one with an invalid value. uvicorn leaves this to
the application, so this pure-ASGI middleware does it before any route runs.

It checks syntax only (RFC 3986 ``uri-host [":" port]``). Deciding which hosts are trusted is
out of scope; set ``SHORTLINKS_BASE_URL`` in deployments reachable by untrusted clients.
"""

import ipaddress
from collections.abc import Awaitable, Callable, MutableMapping
from typing import Any, Final

Scope = MutableMapping[str, Any]
Message = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[Message]]
Send = Callable[[Message], Awaitable[None]]
ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]

# RFC 3986 reg-name / IPv4address characters: unreserved, sub-delims and "%" (pct-encoded).
_REG_NAME_CHARS: Final = frozenset(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~!$&'()*+,;=%"
)
_MAX_PORT: Final = 65535
ERROR_BODY: Final = b'{"detail":"invalid or missing Host header"}'


def _is_valid_port(port: str) -> bool:
    return 1 <= len(port) <= 5 and port.isascii() and port.isdigit() and int(port) <= _MAX_PORT


def is_valid_host(value: bytes) -> bool:
    """Return True if ``value`` is a syntactically valid Host header value (empty is valid)."""
    try:
        text = value.decode("ascii")
    except UnicodeDecodeError:
        return False
    if text.startswith("["):
        end = text.find("]")
        if end == -1:
            return False
        try:
            ipaddress.IPv6Address(text[1:end])
        except ValueError:
            return False
        rest = text[end + 1 :]
        if not rest:
            return True
        return rest.startswith(":") and _is_valid_port(rest[1:])
    host, sep, port = text.partition(":")
    if not all(char in _REG_NAME_CHARS for char in host):
        return False
    return not sep or _is_valid_port(port)


class HostGuardMiddleware:
    """Pure ASGI middleware: 400 unless an HTTP/1.1 request has exactly one valid Host."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope.get("http_version") != "1.1":
            await self.app(scope, receive, send)
            return
        hosts = [value for name, value in scope.get("headers", ()) if name.lower() == b"host"]
        if len(hosts) == 1 and is_valid_host(hosts[0]):
            await self.app(scope, receive, send)
            return
        await send(
            {
                "type": "http.response.start",
                "status": 400,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(ERROR_BODY)).encode("ascii")),
                    (b"connection", b"close"),
                ],
            }
        )
        await send({"type": "http.response.body", "body": ERROR_BODY})
