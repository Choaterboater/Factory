"""Unit and ASGI-level tests for the Host guard (SPEC F2, AC 11-14)."""

import asyncio
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.middleware.base import BaseHTTPMiddleware

from shortlinks_api.hostguard import ERROR_BODY, HostGuardMiddleware, is_valid_host
from shortlinks_api.main import create_app

VALID = [
    b"",
    b"a",
    b"testserver",
    b"localhost:8000",
    b"10.0.0.1:0",
    b"[::1]",
    b"[::1]:65535",
    b"go.internal",
    b"a%20b",
]
INVALID = [
    b"a b",
    b"a/b",
    b"a?b",
    b"a#b",
    b"x@a",
    b"[::1",
    b"[zz]",
    b"a:99999",
    b"a:",
    b"a:123456",
    b"a\tb",
    b"a\x01",
    "é.example".encode(),
    # extras beyond AC 11
    b"[::1]x",
    b"[::1]:",
    b"a]",
    b"a:1:2",
    b"a:+1",
    b"[]",
]


@pytest.mark.parametrize("value", VALID, ids=repr)
def test_valid_hosts(value: bytes) -> None:
    assert is_valid_host(value) is True


@pytest.mark.parametrize("value", INVALID, ids=repr)
def test_invalid_hosts(value: bytes) -> None:
    assert is_valid_host(value) is False


def test_not_base_http_middleware() -> None:
    assert not issubclass(HostGuardMiddleware, BaseHTTPMiddleware)


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.delenv("SHORTLINKS_BASE_URL", raising=False)
    with TestClient(create_app(db_path=str(tmp_path / "g.db"))) as test_client:
        yield test_client


def test_testclient_bad_host_rejected(client: TestClient) -> None:
    response = client.get("/health", headers={"host": "evil.example/abc?x="})
    assert response.status_code == 400
    assert response.content == ERROR_BODY
    assert response.json() == {"detail": "invalid or missing Host header"}
    assert response.headers["connection"] == "close"
    assert response.headers["content-type"] == "application/json"


def test_testclient_good_host_allowed(client: TestClient) -> None:
    response = client.get("/health", headers={"host": "localhost:8000"})
    assert response.status_code == 200


def test_testclient_bad_host_does_not_create(client: TestClient) -> None:
    response = client.post(
        "/links", json={"url": "https://example.com/z", "code": "guarded"}, headers={"host": "a b"}
    )
    assert response.status_code == 400
    assert client.get("/links/guarded").status_code == 404


def http_scope(http_version: str, headers: list[tuple[bytes, bytes]]) -> dict[str, Any]:
    return {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": http_version,
        "method": "GET",
        "scheme": "http",
        "path": "/health",
        "raw_path": b"/health",
        "root_path": "",
        "query_string": b"",
        "headers": headers,
        "client": ("127.0.0.1", 1234),
        "server": ("127.0.0.1", 80),
    }


def run_asgi(app: Any, scope: dict[str, Any]) -> list[dict[str, Any]]:
    sent: list[dict[str, Any]] = []

    async def receive() -> dict[str, Any]:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    asyncio.run(app(scope, receive, send))
    return sent


def status_of(sent: list[dict[str, Any]]) -> int:
    starts = [m for m in sent if m["type"] == "http.response.start"]
    assert len(starts) == 1
    return starts[0]["status"]


def test_asgi_http11_without_host_is_400_and_handler_not_reached(tmp_path: Path) -> None:
    app = create_app(db_path=str(tmp_path / "a.db"))
    reached: list[str] = []

    # Two segments, so the /{code} catch-all does not shadow it.
    @app.get("/probe/handler")
    def probe() -> dict[str, str]:
        reached.append("probe")
        return {"ok": "yes"}

    scope = http_scope("1.1", [])
    scope["path"], scope["raw_path"] = "/probe/handler", b"/probe/handler"
    sent = run_asgi(app, scope)
    assert status_of(sent) == 400
    assert b"".join(m.get("body", b"") for m in sent) == ERROR_BODY
    assert reached == []

    # Control: with a Host header the same request does reach the handler.
    sent = run_asgi(app, {**scope, "headers": [(b"host", b"a")]})
    assert status_of(sent) == 200
    assert reached == ["probe"]


def test_asgi_http10_without_host_passes(tmp_path: Path) -> None:
    app = create_app(db_path=str(tmp_path / "b.db"))
    sent = run_asgi(app, http_scope("1.0", []))
    assert status_of(sent) == 200


class RecordingApp:
    def __init__(self) -> None:
        self.calls: list[str] = []

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        self.calls.append(scope["type"])


def test_middleware_passes_lifespan_through() -> None:
    stub = RecordingApp()
    sent: list[dict[str, Any]] = []

    async def receive() -> dict[str, Any]:
        return {"type": "lifespan.startup"}

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    asyncio.run(HostGuardMiddleware(stub)({"type": "lifespan"}, receive, send))
    assert stub.calls == ["lifespan"]
    assert not any(m["type"].startswith("http.response") for m in sent)


@pytest.mark.parametrize(
    ("version", "headers", "called"),
    [
        ("1.1", [(b"host", b"a")], True),
        ("1.1", [], False),
        ("1.1", [(b"host", b"a"), (b"host", b"a")], False),
        ("1.1", [(b"host", b"a/b")], False),
        ("1.0", [], True),
        ("2", [], True),
    ],
)
def test_middleware_alone(version: str, headers: list[tuple[bytes, bytes]], called: bool) -> None:
    stub = RecordingApp()
    sent = run_asgi(HostGuardMiddleware(stub), http_scope(version, headers))
    assert stub.calls == (["http"] if called else [])
    if not called:
        assert status_of(sent) == 400
