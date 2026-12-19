"""Summary API contract, scaffold removal and the stale state (AC 3-6, 19, 27)."""

import httpx
import pytest

from shop_status_panel import __version__
from shop_status_panel.main import create_app
from shop_status_panel.settings import Settings

from .conftest import SHORTLINKS, TASKS, tiles

ORDER = ["clicks_today", "clicks_total", "top_links", "open_tasks", "invoices_today"]


def test_items_routes_are_gone(make_client):
    assert make_client().get("/items").status_code == 404


def test_health(make_client):
    response = make_client(token="s3cret").get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": __version__}


def test_nothing_configured(make_client):
    response = make_client(panel_tz="Europe/Berlin").get("/api/summary")
    assert response.status_code == 200
    body = response.json()
    assert body["tz"] == "Europe/Berlin"
    assert body["poll_seconds"] == 30
    assert body["stale_after_seconds"] == 120
    assert body["generated_at"] == "2026-12-19T11:00:00+01:00"
    assert [t["key"] for t in body["tiles"]] == ORDER
    for tile in body["tiles"]:
        assert tile["status"] == "not_configured"
        assert tile["value"] is None
        assert tile["items"] == []
        assert tile["updated_at"] is None
        assert set(tile) == {
            "key", "label", "value", "unit", "status", "detail", "updated_at", "items",
        }


@pytest.mark.parametrize("failure", ["http500", "connect"])
def test_one_source_failing_does_not_fail_response(make_client, upstream, failure):
    def broken(request: httpx.Request) -> httpx.Response:
        if failure == "connect":
            raise httpx.ConnectError("refused", request=request)
        return httpx.Response(500)

    upstream.on(SHORTLINKS, broken)
    upstream.value(TASKS, {"value": 7})
    t = tiles(make_client(shortlinks_api_url=SHORTLINKS, tasks_url=TASKS).get("/api/summary"))
    for key in ("clicks_today", "clicks_total", "top_links"):
        assert t[key]["status"] == "error"
        assert t[key]["value"] is None
        assert t[key]["detail"]
    assert t["open_tasks"]["status"] == "ok"
    assert t["open_tasks"]["value"] == 7
    assert t["invoices_today"]["status"] == "not_configured"


def test_stale_then_recovers(make_client, upstream, clock):
    upstream.value(TASKS, {"value": 7})
    client = make_client(tasks_url=TASKS, panel_tz="Europe/Berlin", cache_seconds=15)
    first = tiles(client.get("/api/summary"))["open_tasks"]
    assert first["status"] == "ok"
    assert first["updated_at"] == "2026-12-19T11:00:00+01:00"

    clock.advance(minutes=1)
    upstream.on(TASKS, lambda _r: httpx.Response(503))
    stale = tiles(client.get("/api/summary"))["open_tasks"]
    assert stale["status"] == "stale"
    assert stale["value"] == 7
    assert stale["updated_at"] == "2026-12-19T11:00:00+01:00"
    assert stale["detail"] == "HTTP 503"

    clock.advance(minutes=1)
    upstream.value(TASKS, {"value": 9})
    again = tiles(client.get("/api/summary"))["open_tasks"]
    assert again["status"] == "ok"
    assert again["value"] == 9
    assert again["detail"] is None
    assert again["updated_at"] == "2026-12-19T11:02:00+01:00"


def test_invalid_tz_raises(tmp_path):
    with pytest.raises(ValueError, match="PANEL_TZ"):
        create_app(Settings(panel_tz="Mars/Olympus", db_path=str(tmp_path / "x.db")))


def test_settings_from_env():
    s = Settings.from_env(
        {
            "SHORTLINKS_API_URL": "http://127.0.0.1:8001",
            "TASKS_URL": " ",
            "PANEL_TZ": "Europe/Berlin",
            "PANEL_TOKEN": "t",
            "PANEL_CACHE_SECONDS": "0",
        }
    )
    assert s.shortlinks_api_url == "http://127.0.0.1:8001"
    assert s.tasks_url is None
    assert s.panel_tz == "Europe/Berlin"
    assert s.db_path == "panel.db"
    assert s.token == "t"
    assert s.cache_seconds == 0
    assert Settings.from_env({}).cache_seconds == 15
    with pytest.raises(ValueError, match="PANEL_CACHE_SECONDS"):
        Settings.from_env({"PANEL_CACHE_SECONDS": "soon"})
