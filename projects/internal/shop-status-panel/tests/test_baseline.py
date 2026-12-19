"""Clicks today from the per-day SQLite baseline (AC 11-16)."""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import httpx

from shop_status_panel.baseline import BaselineStore

from .conftest import SHORTLINKS, link, tiles

BERLIN = ZoneInfo("Europe/Berlin")


def berlin(day: int, hour: int, minute: int) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=BERLIN)


def test_store_early_baseline_counts_up(tmp_path):
    store = BaselineStore(str(tmp_path / "b.db"), BERLIN)
    first = store.clicks_today(100, berlin(19, 0, 5))
    assert (first.value, first.detail) == (0, None)
    later = store.clicks_today(142, berlin(19, 14, 0))
    assert (later.value, later.detail) == (42, None)


def test_store_late_baseline_says_since(tmp_path):
    store = BaselineStore(str(tmp_path / "b.db"), BERLIN)
    assert store.clicks_today(100, berlin(19, 9, 12)).detail == "since 09:12"
    later = store.clicks_today(110, berlin(19, 15, 0))
    assert (later.value, later.detail) == (10, "since 09:12")


def test_store_exactly_fifteen_minutes_is_not_late(tmp_path):
    store = BaselineStore(str(tmp_path / "b.db"), BERLIN)
    assert store.clicks_today(1, berlin(19, 0, 15)).detail is None


def test_store_new_local_day(tmp_path):
    store = BaselineStore(str(tmp_path / "b.db"), BERLIN)
    store.clicks_today(100, berlin(19, 0, 5))
    # 23:01 UTC on the 19th is 00:01 on the 20th in Berlin (winter, UTC+1).
    nxt = store.clicks_today(150, datetime(2026, 12, 19, 23, 1, tzinfo=UTC))
    assert (nxt.value, nxt.detail) == (0, None)
    assert store.clicks_today(155, datetime(2026, 12, 19, 23, 30, tzinfo=UTC)).value == 5


def test_store_reset_when_total_drops(tmp_path):
    store = BaselineStore(str(tmp_path / "b.db"), BERLIN)
    store.clicks_today(100, berlin(19, 0, 5))
    dropped = store.clicks_today(80, berlin(19, 13, 40))
    assert (dropped.value, dropped.detail) == (0, "since 13:40")
    after = store.clicks_today(83, berlin(19, 14, 0))
    assert (after.value, after.detail) == (3, "since 13:40")


def test_store_reset_just_after_midnight_still_flagged(tmp_path):
    store = BaselineStore(str(tmp_path / "b.db"), BERLIN)
    store.clicks_today(100, berlin(19, 0, 1))
    assert store.clicks_today(90, berlin(19, 0, 3)).detail == "since 00:03"


def _serve_total(upstream, total: int) -> None:
    upstream.links([link("only", total)])


def test_api_clicks_today_and_new_day(make_client, upstream, clock):
    clock.set(berlin(19, 0, 5))
    client = make_client(shortlinks_api_url=SHORTLINKS, panel_tz="Europe/Berlin")
    _serve_total(upstream, 100)
    today = tiles(client.get("/api/summary"))["clicks_today"]
    assert (today["status"], today["value"], today["detail"]) == ("ok", 0, None)
    assert today["updated_at"] == "2026-12-19T00:05:00+01:00"

    clock.set(berlin(19, 12, 0))
    _serve_total(upstream, 142)
    assert tiles(client.get("/api/summary"))["clicks_today"]["value"] == 42

    clock.set(datetime(2026, 12, 19, 23, 1, tzinfo=UTC))
    _serve_total(upstream, 150)
    assert tiles(client.get("/api/summary"))["clicks_today"]["value"] == 0
    clock.set(datetime(2026, 12, 19, 23, 30, tzinfo=UTC))
    _serve_total(upstream, 155)
    body = client.get("/api/summary").json()
    assert body["generated_at"] == "2026-12-20T00:30:00+01:00"
    assert body["tiles"][0]["value"] == 5


def test_api_late_baseline(make_client, upstream, clock):
    clock.set(berlin(19, 9, 12))
    client = make_client(shortlinks_api_url=SHORTLINKS, panel_tz="Europe/Berlin")
    _serve_total(upstream, 100)
    assert tiles(client.get("/api/summary"))["clicks_today"]["detail"] == "since 09:12"
    clock.set(berlin(19, 17, 0))
    _serve_total(upstream, 120)
    today = tiles(client.get("/api/summary"))["clicks_today"]
    assert (today["value"], today["detail"]) == (20, "since 09:12")


def test_baseline_survives_restart(make_client, upstream, clock):
    clock.set(berlin(19, 0, 5))
    _serve_total(upstream, 100)
    make_client(shortlinks_api_url=SHORTLINKS, panel_tz="Europe/Berlin").get("/api/summary")
    clock.set(berlin(19, 11, 0))
    _serve_total(upstream, 130)
    restarted = make_client(shortlinks_api_url=SHORTLINKS, panel_tz="Europe/Berlin")
    assert tiles(restarted.get("/api/summary"))["clicks_today"]["value"] == 30


def test_failure_keeps_baseline_and_goes_stale(make_client, upstream, clock):
    clock.set(berlin(19, 0, 5))
    client = make_client(shortlinks_api_url=SHORTLINKS, panel_tz="Europe/Berlin")
    _serve_total(upstream, 100)
    client.get("/api/summary")
    clock.set(berlin(19, 9, 0))
    _serve_total(upstream, 110)
    client.get("/api/summary")

    clock.set(berlin(19, 10, 0))
    upstream.on(SHORTLINKS, lambda _r: httpx.Response(500))
    t = tiles(client.get("/api/summary"))
    for key in ("clicks_today", "clicks_total", "top_links"):
        assert t[key]["status"] == "stale"
        assert t[key]["updated_at"] == "2026-12-19T09:00:00+01:00"
        assert "HTTP 500" in t[key]["detail"]
    assert t["clicks_today"]["value"] == 10
    assert t["clicks_total"]["value"] == 110
    assert t["top_links"]["items"] == [{"label": "only", "value": 110}]

    clock.set(berlin(19, 11, 0))
    _serve_total(upstream, 115)
    today = tiles(client.get("/api/summary"))["clicks_today"]
    assert (today["status"], today["value"], today["detail"]) == ("ok", 15, None)


def test_failure_before_any_success_leaves_no_baseline(make_client, upstream, clock):
    clock.set(berlin(19, 0, 5))
    client = make_client(shortlinks_api_url=SHORTLINKS, panel_tz="Europe/Berlin")
    upstream.on(SHORTLINKS, lambda _r: httpx.Response(500))
    assert tiles(client.get("/api/summary"))["clicks_today"]["status"] == "error"
    clock.set(berlin(19, 10, 0))
    _serve_total(upstream, 100)
    today = tiles(client.get("/api/summary"))["clicks_today"]
    assert (today["value"], today["detail"]) == (0, "since 10:00")
