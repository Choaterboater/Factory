"""Shortlinks paging, de-duplication, top links and the page cap (AC 7-10)."""

import httpx

from shop_status_panel.sources import PAGE_SIZE, top_links

from .conftest import SHORTLINKS, link, tiles


def test_pages_until_short_page(make_client, upstream):
    links = [link(f"c{i:03d}", i) for i in range(250)]
    upstream.links(links)
    t = tiles(make_client(shortlinks_api_url=SHORTLINKS).get("/api/summary"))
    assert upstream.offsets() == [0, 100, 200]
    assert all(r.url.params["limit"] == "100" for r in upstream.requests)
    assert all(r.url.path == "/links" for r in upstream.requests)
    assert t["clicks_total"]["status"] == "ok"
    assert t["clicks_total"]["value"] == sum(range(250))


def test_exactly_one_full_page_makes_one_extra_request(make_client, upstream):
    upstream.links([link(f"c{i:03d}", 1) for i in range(100)])
    t = tiles(make_client(shortlinks_api_url=SHORTLINKS + "/").get("/api/summary"))
    assert upstream.offsets() == [0, 100]
    assert t["clicks_total"]["value"] == 100


def test_duplicate_code_across_pages_counted_once(make_client, upstream):
    page1 = [link(f"a{i:03d}", 1) for i in range(99)] + [link("shifted", 50)]
    page2 = [link("shifted", 50), link("last", 2)]

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=page1 if request.url.params["offset"] == "0" else page2)

    upstream.on(SHORTLINKS, handler)
    t = tiles(make_client(shortlinks_api_url=SHORTLINKS).get("/api/summary"))
    assert t["clicks_total"]["value"] == 99 + 50 + 2


def test_top_links(make_client, upstream):
    upstream.links([link("zeta", 5), link("alpha", 5), link("big", 300), link("none", 0), link("small", 1)])
    top = tiles(make_client(shortlinks_api_url=SHORTLINKS).get("/api/summary"))["top_links"]
    assert top["status"] == "ok"
    assert top["value"] is None
    assert top["items"] == [
        {"label": "big", "value": 300},
        {"label": "alpha", "value": 5},
        {"label": "zeta", "value": 5},
    ]


def test_top_links_empty_when_nothing_clicked(make_client, upstream):
    upstream.links([link("a-one", 0), link("b-two", 0)])
    t = tiles(make_client(shortlinks_api_url=SHORTLINKS).get("/api/summary"))
    assert t["top_links"]["items"] == []
    assert t["top_links"]["status"] == "ok"
    assert t["clicks_total"]["value"] == 0


def test_top_links_function_excludes_zero():
    assert top_links({"x": 0}) == []
    assert top_links({"b": 2, "a": 2, "c": 3, "d": 1}) == [("c", 3), ("a", 2), ("b", 2)]


def test_runaway_upstream_stops_at_page_limit(make_client, upstream):
    def endless(request: httpx.Request) -> httpx.Response:
        offset = int(request.url.params["offset"])
        return httpx.Response(200, json=[link(f"n{offset + i}", 1) for i in range(PAGE_SIZE)])

    upstream.on(SHORTLINKS, endless)
    t = tiles(make_client(shortlinks_api_url=SHORTLINKS).get("/api/summary"))
    assert len(upstream.requests) == 1000
    for key in ("clicks_today", "clicks_total", "top_links"):
        assert t[key]["status"] == "error"
        assert "page limit" in t[key]["detail"]


def test_bad_link_shape_is_an_error(make_client, upstream):
    upstream.on(SHORTLINKS, lambda _r: httpx.Response(200, json=[{"code": "x", "clicks": "many"}]))
    t = tiles(make_client(shortlinks_api_url=SHORTLINKS).get("/api/summary"))
    assert t["clicks_total"]["status"] == "error"
    upstream.on(SHORTLINKS, lambda _r: httpx.Response(200, json={"links": []}))
    t = tiles(make_client(shortlinks_api_url=SHORTLINKS).get("/api/summary"))
    assert t["clicks_total"]["status"] == "error"
