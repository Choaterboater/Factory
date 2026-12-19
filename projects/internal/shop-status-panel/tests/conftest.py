"""Shared fixtures: a fake clock and a mock upstream that records every request."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from shop_status_panel.main import create_app
from shop_status_panel.settings import Settings

SHORTLINKS = "http://links.test"
TASKS = "http://tasks.test/open"
INVOICES = "http://invoices.test/today"


class FakeClock:
    def __init__(self, start: datetime) -> None:
        self.now = start

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kwargs: float) -> None:
        self.now = self.now + timedelta(**kwargs)

    def set(self, when: datetime) -> None:
        self.now = when


Handler = Callable[[httpx.Request], httpx.Response]


class Upstream:
    """Routes requests by host to per-host handlers; records requests for assertions."""

    def __init__(self) -> None:
        self.handlers: dict[str, Handler] = {}
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        handler = self.handlers.get(request.url.host)
        if handler is None:
            return httpx.Response(404)
        return handler(request)

    def on(self, url: str, handler: Handler) -> None:
        self.handlers[httpx.URL(url).host] = handler

    def links(self, links: list[dict]) -> None:
        """Serve `links` as shortlinks-api would, honouring limit/offset."""

        def handler(request: httpx.Request) -> httpx.Response:
            limit = int(request.url.params["limit"])
            offset = int(request.url.params["offset"])
            return httpx.Response(200, json=links[offset : offset + limit])

        self.on(SHORTLINKS, handler)

    def value(self, url: str, body: object) -> None:
        self.on(url, lambda _r: httpx.Response(200, json=body))

    def offsets(self, host_url: str = SHORTLINKS) -> list[int]:
        host = httpx.URL(host_url).host
        return [int(r.url.params["offset"]) for r in self.requests if r.url.host == host]


def link(code: str, clicks: int) -> dict:
    return {
        "code": code,
        "url": f"https://example.com/{code}",
        "clicks": clicks,
        "created_at": "2026-12-01T00:00:00Z",
        "last_clicked_at": None,
        "short_url": f"{SHORTLINKS}/{code}",
    }


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock(datetime(2026, 12, 19, 10, 0, tzinfo=UTC))


@pytest.fixture
def upstream() -> Upstream:
    return Upstream()


@pytest.fixture
def make_client(tmp_path, clock, upstream):
    """Build a TestClient for given settings overrides; DB in tmp_path, cache off by default."""

    def make(**overrides: object) -> TestClient:
        values: dict[str, object] = {"db_path": str(tmp_path / "panel.db"), "cache_seconds": 0}
        values.update(overrides)
        app = create_app(
            Settings(**values), transport=httpx.MockTransport(upstream), clock=clock
        )
        return TestClient(app)

    return make


def tiles(response: httpx.Response) -> dict[str, dict]:
    assert response.status_code == 200, response.text
    return {tile["key"]: tile for tile in response.json()["tiles"]}
