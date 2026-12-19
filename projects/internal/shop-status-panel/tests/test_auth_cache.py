"""Optional token and the server-side cache (AC 25-26)."""

from shop_status_panel import main

from .conftest import SHORTLINKS, TASKS, link


def test_token(make_client):
    client = make_client(token="s3cret")
    assert client.get("/api/summary").status_code == 401
    assert client.get("/api/summary", params={"token": "wrong"}).status_code == 401
    assert client.get("/api/summary", params={"token": "s3cret"}).status_code == 200
    assert client.get("/api/summary", headers={"X-Panel-Token": "s3cret"}).status_code == 200
    assert client.get("/api/summary", headers={"X-Panel-Token": "nope"}).status_code == 401
    assert client.get("/").status_code == 200
    assert client.get("/health").status_code == 200


def test_no_token_configured_is_open(make_client):
    assert make_client().get("/api/summary").status_code == 200


def test_compare_digest_is_used():
    assert "secrets.compare_digest" in open(main.__file__, encoding="utf-8").read()


def test_cache(make_client, upstream, clock):
    upstream.links([link("one", 3)])
    upstream.value(TASKS, {"value": 1})
    client = make_client(shortlinks_api_url=SHORTLINKS, tasks_url=TASKS, cache_seconds=15)
    first = client.get("/api/summary").json()
    rounds = len(upstream.requests)
    assert rounds == 2

    clock.advance(seconds=10)
    second = client.get("/api/summary").json()
    assert len(upstream.requests) == rounds
    assert second["generated_at"] == first["generated_at"]

    clock.advance(seconds=6)
    third = client.get("/api/summary").json()
    assert len(upstream.requests) == 2 * rounds
    assert third["generated_at"] != first["generated_at"]


def test_cache_disabled(make_client, upstream, clock):
    upstream.value(TASKS, {"value": 1})
    client = make_client(tasks_url=TASKS, cache_seconds=0)
    client.get("/api/summary")
    client.get("/api/summary")
    assert len(upstream.requests) == 2
