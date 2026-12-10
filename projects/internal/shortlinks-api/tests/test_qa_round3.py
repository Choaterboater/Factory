"""QA round 3 (Sentinel): independent checks of the REVIEW.md round-2 fixes, with data that
differs from the fixer's tests (other surrogates, other body shapes, other repair-only URLs)."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from shortlinks_api.main import create_app

BS = chr(92)  # backslash, built at runtime so no escaping is involved


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.delenv("SHORTLINKS_BASE_URL", raising=False)
    monkeypatch.delenv("SHORTLINKS_DB_PATH", raising=False)
    app = create_app(db_path=str(tmp_path / "r3.db"))
    with TestClient(app, follow_redirects=False, raise_server_exceptions=False) as c:
        yield c


def _post_raw(client: TestClient, raw: bytes):
    return client.post("/links", content=raw, headers={"content-type": "application/json"})


# --- Finding 1: lone surrogates must give 422 JSON, never 500 --------------------------------

@pytest.mark.parametrize(
    "raw",
    [
        rb'{"url":"https://example.org/\udfff"}',  # lone low surrogate at the end
        rb'{"url":"https://example.org/\udbffx"}',  # lone high surrogate, max value
        rb'{"url":"https://example.org/","code":"\udc00\udc00x"}',  # two low surrogates in code
        rb'["\ud800"]',  # wrong body type that echoes a surrogate
        rb'"\ud800"',  # bare string body
        rb'{"url":["\ud800"]}',  # surrogate nested in a list
    ],
)
def test_surrogate_bodies_are_422_json(client: TestClient, raw: bytes) -> None:
    r = _post_raw(client, raw)
    assert r.status_code == 422, r.text
    detail = r.json()["detail"]
    assert isinstance(detail, list) and detail
    assert client.get("/links").json() == []  # nothing stored


def test_valid_surrogate_pair_is_accepted_and_encoded(client: TestClient) -> None:
    pair = (BS + "ud83d" + BS + "ude00").encode("ascii")  # JSON escapes for one emoji
    r = _post_raw(client, b'{"url":"https://example.org/' + pair + b'"}')
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["url"] == "https://example.org/%F0%9F%98%80"
    assert client.get(f"/{body['code']}").headers["location"] == body["url"]


@pytest.mark.parametrize("path", ["/links?limit=%ED%A0%80", "/links?offset=%FF", "/links?limit=1e3"])
def test_bad_bytes_in_query_are_422(client: TestClient, path: str) -> None:
    r = client.get(path)
    assert r.status_code == 422, r.text


@pytest.mark.parametrize("path", ["/%ED%A0%80", "/links/%ED%A0%80"])
def test_bad_bytes_in_path_are_404(client: TestClient, path: str) -> None:
    r = client.get(path)
    assert r.status_code == 404
    assert "detail" in r.json()


def test_validation_error_keeps_fastapi_shape(client: TestClient) -> None:
    r = client.post("/links", json={"url": "https://example.org", "code": 12345})
    assert r.status_code == 422
    (err,) = r.json()["detail"]
    assert err["loc"] == ["body", "code"]
    assert {"type", "loc", "msg", "input"} <= set(err)


# --- Finding 2: URLs that only validate after WHATWG repair are rejected ---------------------

@pytest.mark.parametrize(
    "url",
    [
        f"https://example.net/a{BS}b",
        f"https://example.net{BS}{BS}x",
        f"https:{BS}{BS}example.net/",
        "https:////example.net",
        "https:///example.net/x",
        "https:example.net",
        "//example.net/x",
    ],
)
def test_repair_only_urls_rejected(client: TestClient, url: str) -> None:
    r = client.post("/links", json={"url": url})
    assert r.status_code == 422, r.text
    assert client.get("/links").json() == []


@pytest.mark.parametrize(
    ("url", "stored"),
    [
        ("https://example.net/%5C", "https://example.net/%5C"),  # encoded backslash is fine
        ("HTTPS://Example.NET/Path", "HTTPS://Example.NET/Path"),  # case kept byte for byte
        ("https://example。org/p", "https://example.org/p"),  # ideographic full stop -> '.'
        (
            "https://u:päss@bücher.example:8443/x?q=é#fräg",
            "https://u:p%C3%A4ss@xn--bcher-kva.example:8443/x?q=%C3%A9#fr%C3%A4g",
        ),
        ("https://[::1]:8080/a", "https://[::1]:8080/a"),
    ],
)
def test_accepted_urls_store_location_form(client: TestClient, url: str, stored: str) -> None:
    r = client.post("/links", json={"url": url})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["url"] == stored
    assert client.get(f"/{body['code']}").headers["location"] == stored


# --- Finding 3: HEAD /{code} redirects without counting ---------------------------------------

def test_head_redirect_does_not_count(client: TestClient) -> None:
    code = client.post("/links", json={"url": "https://example.org/h", "code": "hd_1"}).json()["code"]
    for _ in range(3):
        h = client.head(f"/{code}")
        assert h.status_code == 302
        assert h.headers["location"] == "https://example.org/h"
    assert client.get(f"/links/{code}").json()["clicks"] == 0
    client.get(f"/{code}")
    stats = client.get(f"/links/{code}").json()
    assert stats["clicks"] == 1 and stats["last_clicked_at"] is not None


def test_head_unknown_and_deleted_is_404(client: TestClient) -> None:
    assert client.head("/zzz999").status_code == 404
    client.post("/links", json={"url": "https://example.org/d", "code": "gone"})
    client.delete("/links/gone")
    assert client.head("/gone").status_code == 404


def test_openapi_still_lists_spec_operations(client: TestClient) -> None:
    paths = client.get("/openapi.json").json()["paths"]
    assert {"post", "get"} <= set(paths["/links"])
    assert {"get", "delete"} <= set(paths["/links/{code}"])
    assert "get" in paths["/{code}"] and "get" in paths["/health"]
