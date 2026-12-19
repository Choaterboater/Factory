"""Sentinel's spec-driven acceptance tests: one or more tests per SPEC.md criterion (AC 1-28).

Written from SPEC.md only, with their own mock upstream and clock, so they don't share
assumptions with the builder's tests.
"""

import json
import math
import re
import secrets
import tomllib
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi.testclient import TestClient

import shop_status_panel
from shop_status_panel.main import create_app
from shop_status_panel.settings import Settings

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "src" / "shop_status_panel" / "static" / "panel.html"
BERLIN = ZoneInfo("Europe/Berlin")
KEYS = ["clicks_today", "clicks_total", "top_links", "open_tasks", "invoices_today"]
SL = "http://sl.example"
TASKS = "http://tasks.example/open"
INV = "http://inv.example/today"


class Clock:
    def __init__(self, when: datetime) -> None:
        self.now = when

    def __call__(self) -> datetime:
        return self.now


class Mock:
    """Per-host handlers; records requests."""

    def __init__(self) -> None:
        self.routes: dict[str, object] = {}
        self.log: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.log.append(request)
        handler = self.routes.get(request.url.host)
        if handler is None:
            return httpx.Response(404)
        return handler(request)

    def set(self, url: str, handler) -> None:
        self.routes[httpx.URL(url).host] = handler

    def links(self, rows: list[dict]) -> None:
        def h(req: httpx.Request) -> httpx.Response:
            lim = int(req.url.params["limit"])
            off = int(req.url.params["offset"])
            return httpx.Response(200, json=rows[off : off + lim])

        self.set(SL, h)

    def total(self, n: int) -> None:
        self.links([{"code": "only", "clicks": n}])

    def count(self, host_url: str) -> int:
        host = httpx.URL(host_url).host
        return sum(1 for r in self.log if r.url.host == host)


def lk(code: str, clicks: int) -> dict:
    return {"code": code, "url": f"https://x.example/{code}", "clicks": clicks,
            "created_at": "2026-12-01T00:00:00Z", "last_clicked_at": None,
            "short_url": f"{SL}/{code}"}


def berlin(y, mo, d, h, mi) -> datetime:
    return datetime(y, mo, d, h, mi, tzinfo=BERLIN)


@pytest.fixture
def mock() -> Mock:
    return Mock()


@pytest.fixture
def clock() -> Clock:
    return Clock(datetime(2026, 12, 19, 9, 0, tzinfo=UTC))


@pytest.fixture
def build(tmp_path, mock, clock):
    def make(**kw) -> TestClient:
        values = {"db_path": str(tmp_path / "acc.db"), "cache_seconds": 0}
        values.update(kw)
        return TestClient(create_app(Settings(**values), transport=httpx.MockTransport(mock),
                                     clock=clock))

    return make


def get_tiles(client: TestClient, **params) -> dict[str, dict]:
    r = client.get("/api/summary", params=params)
    assert r.status_code == 200, r.text
    body = r.json()
    assert [t["key"] for t in body["tiles"]] == KEYS
    return {t["key"]: t for t in body["tiles"]}


# ---------------------------------------------------------------- AC 1-4 build/scaffold

def test_ac1_runtime_deps():
    deps = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["dependencies"]
    names = {re.split(r"[<>=!~\[ ]", d, maxsplit=1)[0].lower() for d in deps}
    assert {"httpx", "tzdata", "fastapi"} <= names


def test_ac3_items_gone(build):
    c = build()
    assert c.get("/items").status_code == 404
    assert c.get("/items/1").status_code == 404
    src = "\n".join(p.read_text(encoding="utf-8") for p in (ROOT / "src").rglob("*.py"))
    assert "ItemStore" not in src
    assert not re.search(r"class Item\w*\(", src)


def test_ac4_health_without_token(build):
    c = build(token="s3cret")
    r = c.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "version": shop_status_panel.__version__}
    assert shop_status_panel.__version__ == tomllib.loads(
        (ROOT / "pyproject.toml").read_text())["project"]["version"]


# ---------------------------------------------------------------- AC 5-6 summary

def test_ac5_nothing_configured(build):
    c = build()
    r = c.get("/api/summary")
    assert r.status_code == 200
    body = r.json()
    assert body["poll_seconds"] == 30 and body["stale_after_seconds"] == 120
    assert body["tz"] == "UTC"
    assert datetime.fromisoformat(body["generated_at"]).utcoffset() is not None
    assert [t["key"] for t in body["tiles"]] == KEYS
    for t in body["tiles"]:
        assert t["status"] == "not_configured" and t["value"] is None
        assert set(t) == {"key", "label", "value", "unit", "status", "detail", "updated_at",
                          "items"}
    labels = [t["label"] for t in body["tiles"]]
    assert labels == ["Clicks today", "Total clicks", "Top links", "Open tasks",
                      "Invoices today"]


@pytest.mark.parametrize("failure", ["http500", "connect"])
def test_ac6_one_source_failing(build, mock, failure):
    if failure == "http500":
        mock.set(SL, lambda r: httpx.Response(500, text="boom"))
    else:
        def boom(r):
            raise httpx.ConnectError("refused", request=r)
        mock.set(SL, boom)
    mock.set(TASKS, lambda r: httpx.Response(200, json={"value": 7}))
    t = get_tiles(build(shortlinks_api_url=SL, tasks_url=TASKS))
    for k in ("clicks_today", "clicks_total", "top_links"):
        assert t[k]["status"] == "error" and t[k]["detail"] and t[k]["value"] is None
    assert t["open_tasks"]["status"] == "ok" and t["open_tasks"]["value"] == 7
    assert t["invoices_today"]["status"] == "not_configured"


# ---------------------------------------------------------------- AC 7-10 shortlinks

def test_ac7_paging_250(build, mock):
    rows = [lk(f"c{i:03d}", i) for i in range(250)]
    mock.links(rows)
    t = get_tiles(build(shortlinks_api_url=SL + "/"))  # trailing slash tolerated
    reqs = [r for r in mock.log if r.url.host == "sl.example"]
    assert [r.url.path for r in reqs] == ["/links"] * 3
    assert [r.url.params["offset"] for r in reqs] == ["0", "100", "200"]
    assert all(r.url.params["limit"] == "100" for r in reqs)
    assert t["clicks_total"]["value"] == sum(range(250))


def test_ac7_exactly_100(build, mock):
    mock.links([lk(f"c{i}", 1) for i in range(100)])
    t = get_tiles(build(shortlinks_api_url=SL))
    assert [r.url.params["offset"] for r in mock.log] == ["0", "100"]
    assert t["clicks_total"]["value"] == 100


def test_ac7_empty_upstream(build, mock):
    mock.links([])
    t = get_tiles(build(shortlinks_api_url=SL))
    assert t["clicks_total"]["value"] == 0 and t["clicks_total"]["status"] == "ok"
    assert t["top_links"]["items"] == []


def test_ac8_dedupe(build, mock):
    page1 = [lk(f"a{i}", 1) for i in range(99)] + [lk("dup", 50)]
    page2 = [lk("dup", 50), lk("z", 3)]

    def h(req):
        return httpx.Response(200, json=page1 if req.url.params["offset"] == "0" else page2)

    mock.set(SL, h)
    t = get_tiles(build(shortlinks_api_url=SL))
    assert t["clicks_total"]["value"] == 99 + 50 + 3


def test_ac9_top_links(build, mock):
    mock.links([lk("b", 5), lk("a", 5), lk("zero", 0), lk("c", 9), lk("d", 1), lk("e", 5)])
    t = get_tiles(build(shortlinks_api_url=SL))["top_links"]
    assert t["status"] == "ok" and t["value"] is None
    assert t["items"] == [{"label": "c", "value": 9}, {"label": "a", "value": 5},
                          {"label": "b", "value": 5}]


def test_ac9_top_links_fewer_than_three_and_zeros(build, mock):
    mock.links([lk("z", 0), lk("y", 2)])
    t = get_tiles(build(shortlinks_api_url=SL))["top_links"]
    assert t["items"] == [{"label": "y", "value": 2}]


def test_ac9_no_clicked_links(build, mock):
    mock.links([lk("z", 0), lk("y", 0)])
    t = get_tiles(build(shortlinks_api_url=SL))["top_links"]
    assert t["items"] == [] and t["status"] == "ok"


def test_ac10_runaway(build, mock):
    def h(req):
        off = int(req.url.params["offset"])
        return httpx.Response(200, json=[lk(f"r{off + i}", 1) for i in range(100)])

    mock.set(SL, h)
    t = get_tiles(build(shortlinks_api_url=SL))
    assert mock.count(SL) == 1000
    for k in ("clicks_today", "clicks_total", "top_links"):
        assert t[k]["status"] == "error" and t[k]["value"] is None
        assert "page limit" in t[k]["detail"]


# ---------------------------------------------------------------- AC 11-16 clicks today

def test_ac11_early_baseline(build, mock, clock):
    c = build(shortlinks_api_url=SL, panel_tz="Europe/Berlin")
    clock.now = berlin(2026, 12, 19, 0, 5)
    mock.total(100)
    t = get_tiles(c)["clicks_today"]
    assert (t["value"], t["detail"], t["status"]) == (0, None, "ok")
    clock.now = berlin(2026, 12, 19, 15, 0)
    mock.total(142)
    t = get_tiles(c)["clicks_today"]
    assert (t["value"], t["detail"]) == (42, None)


def test_ac12_late_baseline(build, mock, clock):
    c = build(shortlinks_api_url=SL, panel_tz="Europe/Berlin")
    clock.now = berlin(2026, 12, 19, 9, 12)
    mock.total(500)
    t = get_tiles(c)["clicks_today"]
    assert (t["value"], t["detail"]) == (0, "since 09:12")
    clock.now = berlin(2026, 12, 19, 17, 45)
    mock.total(510)
    t = get_tiles(c)["clicks_today"]
    assert (t["value"], t["detail"]) == (10, "since 09:12")


def test_ac12_sixteen_minutes_is_late(build, mock, clock):
    c = build(shortlinks_api_url=SL, panel_tz="Europe/Berlin")
    clock.now = berlin(2026, 12, 19, 0, 16)
    mock.total(1)
    assert get_tiles(c)["clicks_today"]["detail"] == "since 00:16"


def test_ac13_next_local_day(build, mock, clock):
    c = build(shortlinks_api_url=SL, panel_tz="Europe/Berlin")
    clock.now = berlin(2026, 12, 19, 0, 2)
    mock.total(100)
    get_tiles(c)
    mock.total(140)
    clock.now = datetime(2026, 12, 19, 22, 30, tzinfo=UTC)  # 23:30 Berlin, still the 19th
    assert get_tiles(c)["clicks_today"]["value"] == 40
    # 23:01 UTC = 00:01 Berlin on the 20th
    clock.now = datetime(2026, 12, 19, 23, 1, tzinfo=UTC)
    mock.total(150)
    t = get_tiles(c)["clicks_today"]
    assert (t["value"], t["detail"]) == (0, None)
    clock.now = datetime(2026, 12, 19, 23, 30, tzinfo=UTC)
    mock.total(155)
    t = get_tiles(c)
    assert t["clicks_today"]["value"] == 5
    assert t["clicks_today"]["updated_at"].startswith("2026-12-20T00:30:00+01:00")


def test_ac13_utc_2330_is_next_day_in_berlin(build, mock, clock, tmp_path):
    # First fetch ever at 23:30 UTC 19th -> 00:30 Berlin 20th: a late baseline on the 20th.
    c = build(shortlinks_api_url=SL, panel_tz="Europe/Berlin")
    clock.now = datetime(2026, 12, 19, 23, 30, tzinfo=UTC)
    mock.total(7)
    t = get_tiles(c)["clicks_today"]
    assert t["detail"] == "since 00:30"
    import sqlite3
    days = [r[0] for r in sqlite3.connect(tmp_path / "acc.db").execute("SELECT day FROM baselines")]
    assert days == ["2026-12-20"]


def test_ac14_reset_on_drop(build, mock, clock):
    c = build(shortlinks_api_url=SL, panel_tz="Europe/Berlin")
    clock.now = berlin(2026, 12, 19, 0, 3)
    mock.total(100)
    get_tiles(c)
    clock.now = berlin(2026, 12, 19, 11, 20)
    mock.total(80)
    t = get_tiles(c)["clicks_today"]
    assert (t["value"], t["detail"]) == (0, "since 11:20")
    clock.now = berlin(2026, 12, 19, 12, 0)
    mock.total(86)
    t = get_tiles(c)["clicks_today"]
    assert (t["value"], t["detail"]) == (6, "since 11:20")


def test_ac15_restart(build, mock, clock):
    clock.now = berlin(2026, 12, 19, 0, 1)
    mock.total(100)
    get_tiles(build(shortlinks_api_url=SL, panel_tz="Europe/Berlin"))
    clock.now = berlin(2026, 12, 19, 13, 0)
    mock.total(130)
    a = get_tiles(build(shortlinks_api_url=SL, panel_tz="Europe/Berlin"))["clicks_today"]
    b = get_tiles(build(shortlinks_api_url=SL, panel_tz="Europe/Berlin"))["clicks_today"]
    assert a["value"] == b["value"] == 30
    assert a["detail"] is None


def test_ac16_failure_keeps_baseline(build, mock, clock, tmp_path):
    import sqlite3
    c = build(shortlinks_api_url=SL, panel_tz="Europe/Berlin")
    clock.now = berlin(2026, 12, 19, 0, 1)
    mock.total(100)
    get_tiles(c)
    clock.now = berlin(2026, 12, 19, 9, 0)
    mock.total(120)
    assert get_tiles(c)["clicks_today"]["value"] == 20
    before = list(sqlite3.connect(tmp_path / "acc.db").execute("SELECT * FROM baselines"))
    mock.set(SL, lambda r: httpx.Response(503))
    clock.now = berlin(2026, 12, 19, 9, 1)
    t = get_tiles(c)
    for k in ("clicks_today", "clicks_total", "top_links"):
        assert t[k]["status"] == "stale" and t[k]["detail"]
    assert t["clicks_today"]["value"] == 20
    assert t["clicks_today"]["updated_at"] == "2026-12-19T09:00:00+01:00"
    after = list(sqlite3.connect(tmp_path / "acc.db").execute("SELECT * FROM baselines"))
    assert before == after


def test_ac16_failure_on_new_day_creates_no_baseline(build, mock, clock, tmp_path):
    import sqlite3
    mock.set(SL, lambda r: httpx.Response(500))
    c = build(shortlinks_api_url=SL, panel_tz="Europe/Berlin")
    clock.now = berlin(2026, 12, 19, 0, 1)
    t = get_tiles(c)["clicks_today"]
    assert t["status"] == "error" and t["value"] is None
    db = tmp_path / "acc.db"
    if db.exists():
        assert list(sqlite3.connect(db).execute("SELECT * FROM baselines")) == []


# ---------------------------------------------------------------- AC 17-18 JSON sources

def test_ac17_tasks_and_invoices(build, mock):
    mock.set(TASKS, lambda r: httpx.Response(200, json={"value": 7}))
    mock.set(INV, lambda r: httpx.Response(200, json={"value": 1250.5, "unit": "EUR"}))
    t = get_tiles(build(tasks_url=TASKS, invoices_url=INV))
    assert {k: t["open_tasks"][k] for k in ("status", "value", "unit")} == \
        {"status": "ok", "value": 7, "unit": None}
    assert {k: t["invoices_today"][k] for k in ("status", "value", "unit")} == \
        {"status": "ok", "value": 1250.5, "unit": "EUR"}
    assert isinstance(t["open_tasks"]["value"], int)


def _raise_timeout(r):
    raise httpx.ReadTimeout("slow", request=r)


def _raise_connect_timeout(r):
    raise httpx.ConnectTimeout("slow", request=r)


BAD = {
    "404": lambda r: httpx.Response(404, json={"value": 7}),
    "not_json": lambda r: httpx.Response(200, text="<html>hi</html>"),
    "missing_value": lambda r: httpx.Response(200, json={"count": 7}),
    "string": lambda r: httpx.Response(200, json={"value": "7"}),
    "true": lambda r: httpx.Response(200, json={"value": True}),
    "false": lambda r: httpx.Response(200, json={"value": False}),
    "nan": lambda r: httpx.Response(200, content=b'{"value": NaN}',
                                    headers={"content-type": "application/json"}),
    "inf": lambda r: httpx.Response(200, content=b'{"value": Infinity}'),
    "neg_inf": lambda r: httpx.Response(200, content=b'{"value": -Infinity}'),
    "null": lambda r: httpx.Response(200, json={"value": None}),
    "list": lambda r: httpx.Response(200, json=[7]),
    "bare_number": lambda r: httpx.Response(200, json=7),
    "read_timeout": _raise_timeout,
    "connect_timeout": _raise_connect_timeout,
}


@pytest.mark.parametrize("case", sorted(BAD))
@pytest.mark.parametrize("which", ["tasks", "invoices"])
def test_ac18_bad_values_are_errors(build, mock, case, which):
    url, key, setting = (TASKS, "open_tasks", "tasks_url") if which == "tasks" else \
        (INV, "invoices_today", "invoices_url")
    mock.set(url, BAD[case])
    t = get_tiles(build(**{setting: url}))[key]
    assert t["status"] == "error", t
    assert t["value"] is None
    assert isinstance(t["detail"], str) and t["detail"].strip()


def test_ac18_response_json_never_contains_nan(build, mock):
    mock.set(TASKS, BAD["nan"])
    r = build(tasks_url=TASKS).get("/api/summary")
    json.loads(r.text, parse_constant=lambda c: pytest.fail(f"non-JSON constant {c}"))


# ---------------------------------------------------------------- AC 19 stale

def test_ac19_stale_then_ok(build, mock, clock):
    c = build(tasks_url=TASKS, panel_tz="Europe/Berlin", cache_seconds=15)
    mock.set(TASKS, lambda r: httpx.Response(200, json={"value": 7}))
    clock.now = berlin(2026, 12, 19, 10, 0)
    t = get_tiles(c)["open_tasks"]
    assert t["status"] == "ok" and t["updated_at"] == "2026-12-19T10:00:00+01:00"
    mock.set(TASKS, lambda r: httpx.Response(502))
    clock.now = berlin(2026, 12, 19, 10, 1)
    t = get_tiles(c)["open_tasks"]
    assert t["status"] == "stale" and t["value"] == 7
    assert t["updated_at"] == "2026-12-19T10:00:00+01:00"
    assert t["detail"] and "502" in t["detail"]
    mock.set(TASKS, lambda r: httpx.Response(200, json={"value": 9}))
    clock.now = berlin(2026, 12, 19, 10, 2)
    t = get_tiles(c)["open_tasks"]
    assert (t["status"], t["value"], t["detail"]) == ("ok", 9, None)
    assert t["updated_at"] == "2026-12-19T10:02:00+01:00"


def test_ac19_stale_is_per_process_not_shared(build, mock, clock):
    mock.set(TASKS, lambda r: httpx.Response(200, json={"value": 7}))
    get_tiles(build(tasks_url=TASKS))
    mock.set(TASKS, lambda r: httpx.Response(500))
    t = get_tiles(build(tasks_url=TASKS))["open_tasks"]  # a new app never succeeded
    assert t["status"] == "error" and t["value"] is None


# ---------------------------------------------------------------- AC 20-24 page

@pytest.fixture(scope="module")
def html() -> str:
    return PAGE.read_text(encoding="utf-8")


def test_ac20_served(build, html):
    for token in (None, "s3cret"):
        r = build(token=token).get("/")
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("text/html")
        assert r.text == html


def test_ac20_page_in_wheel_layout():
    # hatch packages src/shop_status_panel; the page lives inside it, next to the module.
    assert PAGE.parent.parent == Path(shop_status_panel.__file__).parent


def test_ac21_es5(html):
    assert 'type="module"' not in html and "type='module'" not in html
    scripts = re.findall(r"<script[^>]*>(.*?)</script>", html, re.S | re.I)
    assert scripts and any(s.strip() for s in scripts)
    for body in scripts:
        for bad in ("import ", "export ", "=>", "let ", "const ", "`", "async ", "await ",
                    "?.", "??", "globalThis", "class "):
            assert bad not in body, bad


def test_ac22_self_contained(html):
    assert not re.search(r"""(src|href)\s*=\s*["']?\s*(https?:)?//""", html, re.I)
    assert not re.search(r"<link[^>]*stylesheet", html, re.I)
    assert not re.search(r"<script[^>]*\bsrc\s*=", html, re.I)
    assert "@import" not in html and "url(" not in html


def test_ac23_hooks(html):
    for needle in ("/api/summary", "visibilitychange", "online", "wakeLock", "localStorage",
                   "XMLHttpRequest", '<meta name="viewport"', 'id="age"', 'id="banner"'):
        assert needle in html, needle
    for key in KEYS:
        assert html.count(f'id="tile-{key}"') == 1, key


def test_ac23_page_behaviour_details(html):
    # Spec "Page behaviour": backoff 5,10,20,40,60; X-Panel-Token header; 6 h reload; textContent.
    assert re.search(r"5\s*,\s*10\s*,\s*20\s*,\s*40\s*,\s*60", html)
    assert "X-Panel-Token" in html
    assert "location.reload" in html
    assert "textContent" in html and "innerHTML" not in html
    assert "OFFLINE" in html and "STALE" in html and "not connected" in html


def test_ac24_orientation(html):
    style = "".join(re.findall(r"<style[^>]*>(.*?)</style>", html, re.S))
    assert re.search(r"@media\s*\(\s*orientation\s*:\s*portrait\s*\)", style)
    assert re.search(r"@media\s*\(\s*orientation\s*:\s*landscape\s*\)", style)


# ---------------------------------------------------------------- AC 25-27 LAN safety

def test_ac25_token(build):
    c = build(token="s3cret")
    assert c.get("/api/summary").status_code == 401
    assert c.get("/api/summary", params={"token": "wrong"}).status_code == 401
    assert c.get("/api/summary", params={"token": ""}).status_code == 401
    assert c.get("/api/summary", headers={"X-Panel-Token": "wrong"}).status_code == 401
    assert c.get("/api/summary", params={"token": "s3cret"}).status_code == 200
    assert c.get("/api/summary", headers={"X-Panel-Token": "s3cret"}).status_code == 200
    assert c.get("/").status_code == 200
    assert c.get("/health").status_code == 200


def test_ac25_non_ascii_token_does_not_crash(build):
    c = build(token="s3cret")
    r = c.get("/api/summary", params={"token": "sécret€"})
    assert r.status_code == 401


def test_ac25_uses_compare_digest(build, monkeypatch):
    calls = []
    real = secrets.compare_digest

    def spy(a, b):
        calls.append((a, b))
        return real(a, b)

    monkeypatch.setattr(secrets, "compare_digest", spy)
    c = build(token="s3cret")
    assert c.get("/api/summary", params={"token": "s3cret"}).status_code == 200
    assert calls


def test_ac26_cache(build, mock, clock):
    mock.links([lk("a", 3)])
    mock.set(TASKS, lambda r: httpx.Response(200, json={"value": 1}))
    mock.set(INV, lambda r: httpx.Response(200, json={"value": 2}))
    c = build(shortlinks_api_url=SL, tasks_url=TASKS, invoices_url=INV, cache_seconds=15)
    start = clock.now
    a = c.get("/api/summary").json()
    n = len(mock.log)
    assert n == 3
    clock.now = start + timedelta(seconds=10)
    b = c.get("/api/summary").json()
    assert len(mock.log) == n and a["generated_at"] == b["generated_at"]
    clock.now = start + timedelta(seconds=16)
    d = c.get("/api/summary").json()
    assert len(mock.log) == 2 * n and d["generated_at"] != a["generated_at"]


def test_ac26_cache_default_is_15(monkeypatch):
    for var in ("PANEL_CACHE_SECONDS", "PANEL_TZ", "PANEL_TOKEN", "SHORTLINKS_API_URL",
                "TASKS_URL", "INVOICES_URL", "PANEL_DB_PATH"):
        monkeypatch.delenv(var, raising=False)
    s = Settings.from_env()
    assert s.cache_seconds == 15 and s.panel_tz == "UTC" and s.db_path == "panel.db"
    assert s.token is None and s.shortlinks_api_url is None


def test_ac26_cache_zero_disables(build, mock, clock, monkeypatch):
    monkeypatch.setenv("PANEL_CACHE_SECONDS", "0")
    s = Settings.from_env()
    assert s.cache_seconds == 0
    mock.set(TASKS, lambda r: httpx.Response(200, json={"value": 1}))
    c = build(tasks_url=TASKS, cache_seconds=s.cache_seconds)
    c.get("/api/summary")
    c.get("/api/summary")
    assert mock.count(TASKS) == 2


def test_ac26_cache_not_bypassed_by_token_query(build, mock, clock):
    mock.set(TASKS, lambda r: httpx.Response(200, json={"value": 1}))
    c = build(tasks_url=TASKS, token="t", cache_seconds=15)
    c.get("/api/summary", params={"token": "t"})
    c.get("/api/summary", headers={"X-Panel-Token": "t"})
    assert mock.count(TASKS) == 1


@pytest.mark.parametrize("tz", ["Mars/Olympus", "", "../etc/passwd"])
def test_ac27_invalid_tz(tmp_path, tz):
    with pytest.raises(ValueError) as e:
        create_app(Settings(panel_tz=tz, db_path=str(tmp_path / "x.db")))
    assert "PANEL_TZ" in str(e.value)


def test_ac27_valid_tz_reported(build):
    body = build(panel_tz="Europe/Berlin").get("/api/summary").json()
    assert body["tz"] == "Europe/Berlin"
    assert datetime.fromisoformat(body["generated_at"]).utcoffset() == timedelta(hours=1)


# ---------------------------------------------------------------- AC 28 README

def test_ac28_readme():
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    low = text.lower()
    for var in ("SHORTLINKS_API_URL", "TASKS_URL", "INVOICES_URL", "PANEL_TZ", "PANEL_DB_PATH",
                "PANEL_TOKEN", "PANEL_CACHE_SECONDS"):
        assert f"| `{var}`" in text, var
    for needle in ("0.0.0.0", "add to home screen", "?token=", "stay awake while charging",
                   "fully kiosk", "wake lock", "https", '{"value": 7}', '"unit": "eur"',
                   "no tasks api"):
        assert needle in low, needle
    assert "/items" not in text and "ItemStore" not in text


# ---------------------------------------------------------------- extra probes

def test_values_are_finite_numbers_everywhere(build, mock):
    mock.links([lk("a", 10**15), lk("b", 1)])
    t = get_tiles(build(shortlinks_api_url=SL))
    assert t["clicks_total"]["value"] == 10**15 + 1
    assert all(v["value"] is None or math.isfinite(v["value"]) for v in t.values())


@pytest.mark.parametrize("bad", [
    {"code": "a"},
    {"code": "a", "clicks": "3"},
    {"code": "a", "clicks": -1},
    {"code": 5, "clicks": 1},
    {"code": "a", "clicks": True},
])
def test_bad_link_rows_are_errors_not_numbers(build, mock, bad):
    mock.links([lk("ok", 3), bad])
    t = get_tiles(build(shortlinks_api_url=SL))
    assert t["clicks_total"]["status"] == "error" and t["clicks_total"]["value"] is None


def test_redirect_is_not_followed_silently(build, mock):
    mock.set(TASKS, lambda r: httpx.Response(302, headers={"location": "http://evil.example/"}))
    t = get_tiles(build(tasks_url=TASKS))["open_tasks"]
    assert t["status"] == "error"
    assert all(r.url.host != "evil.example" for r in mock.log)
