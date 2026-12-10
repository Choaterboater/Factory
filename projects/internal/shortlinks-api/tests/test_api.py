import re
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from shortlinks_api.main import create_app

LINK_KEYS = {"code", "url", "short_url", "clicks", "created_at", "last_clicked_at"}


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "links.db"


@pytest.fixture
def client(db_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.delenv("SHORTLINKS_BASE_URL", raising=False)
    with TestClient(create_app(db_path=str(db_path)), follow_redirects=False) as test_client:
        yield test_client


def create(client: TestClient, url: str = "https://example.com/a", **extra: str) -> dict:
    response = client.post("/links", json={"url": url, **extra})
    assert response.status_code == 201, response.text
    return response.json()


def test_health(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": "0.1.0"}


def test_create_random_code(client: TestClient) -> None:
    link = create(client)
    assert set(link) == LINK_KEYS
    assert re.fullmatch(r"[A-Za-z0-9]{7}", link["code"])
    assert link["url"] == "https://example.com/a"
    assert link["clicks"] == 0
    assert link["last_clicked_at"] is None
    assert link["short_url"] == f"http://testserver/{link['code']}"


@pytest.mark.parametrize("base", ["https://go.internal", "https://go.internal/"])
def test_short_url_uses_base_url_env(
    base: str, db_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SHORTLINKS_BASE_URL", base)
    with TestClient(create_app(db_path=str(db_path))) as client:
        link = create(client)
    assert link["short_url"] == f"https://go.internal/{link['code']}"


def test_create_custom_code_and_conflict(client: TestClient) -> None:
    link = create(client, "https://example.com", code="docs-home")
    assert link["code"] == "docs-home"
    response = client.post("/links", json={"url": "https://example.com", "code": "docs-home"})
    assert response.status_code == 409
    assert "detail" in response.json()


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"url": "not a url"},
        {"url": "ftp://example.com"},
        {"url": "https://example.com/" + "a" * 2048},
        {"url": "https://example.com", "code": "ab"},
        {"url": "https://example.com", "code": "a" * 33},
        {"url": "https://example.com", "code": "bad code!"},
        {"url": "https://example.com", "code": "links"},
        {"url": "https://example.com", "code": "health"},
        {"url": "https://example.com", "code": "docs"},
    ],
)
def test_create_validation(client: TestClient, payload: dict) -> None:
    assert client.post("/links", json=payload).status_code == 422


def test_generated_codes_are_distinct(client: TestClient) -> None:
    codes = {create(client, f"https://example.com/{i}")["code"] for i in range(50)}
    assert len(codes) == 50


def test_redirect(client: TestClient) -> None:
    link = create(client, "https://example.com/target?q=1")
    response = client.get(f"/{link['code']}")
    assert response.status_code == 302
    assert response.headers["location"] == "https://example.com/target?q=1"


def test_clicks_are_counted_per_link(client: TestClient) -> None:
    link = create(client)
    other = create(client, "https://example.com/other")
    for _ in range(3):
        assert client.get(f"/{link['code']}").status_code == 302
    stats = client.get(f"/links/{link['code']}").json()
    assert stats["clicks"] == 3
    assert stats["last_clicked_at"] is not None
    assert client.get(f"/links/{other['code']}").json()["clicks"] == 0


def test_inspect_does_not_count(client: TestClient) -> None:
    link = create(client)
    first = client.get(f"/links/{link['code']}")
    second = client.get(f"/links/{link['code']}")
    assert first.status_code == 200
    assert set(first.json()) == LINK_KEYS
    assert first.json()["clicks"] == second.json()["clicks"] == 0


def test_unknown_code_404(client: TestClient) -> None:
    for path in ("/nope123", "/links/nope123"):
        response = client.get(path)
        assert response.status_code == 404
        assert "detail" in response.json()


def test_list_newest_first_and_pagination(client: TestClient) -> None:
    codes = [create(client, f"https://example.com/{i}")["code"] for i in range(3)]
    listed = client.get("/links").json()
    assert [link["code"] for link in listed] == codes[::-1]
    assert all(set(link) == LINK_KEYS for link in listed)
    page = client.get("/links", params={"limit": 1, "offset": 1}).json()
    assert [link["code"] for link in page] == [codes[1]]
    assert client.get("/links", params={"limit": 0}).status_code == 422
    assert client.get("/links", params={"limit": 101}).status_code == 422
    assert client.get("/links", params={"offset": -1}).status_code == 422


def test_delete(client: TestClient) -> None:
    code = create(client)["code"]
    response = client.delete(f"/links/{code}")
    assert response.status_code == 204
    assert response.content == b""
    assert client.get(f"/{code}").status_code == 404
    assert client.get(f"/links/{code}").status_code == 404
    assert client.delete(f"/links/{code}").status_code == 404


def test_persistence_across_restart(db_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SHORTLINKS_DB_PATH", str(db_path))
    with TestClient(create_app(), follow_redirects=False) as client:
        code = create(client)["code"]
        assert client.get(f"/{code}").status_code == 302
    assert db_path.exists()
    with TestClient(create_app(), follow_redirects=False) as client:
        stats = client.get(f"/links/{code}")
    assert stats.status_code == 200
    assert stats.json()["clicks"] == 1


def test_concurrent_clicks(client: TestClient) -> None:
    code = create(client)["code"]
    with ThreadPoolExecutor(max_workers=20) as pool:
        statuses = list(pool.map(lambda _: client.get(f"/{code}").status_code, range(20)))
    assert statuses == [302] * 20
    assert client.get(f"/links/{code}").json()["clicks"] == 20


def test_routes_and_docs(client: TestClient) -> None:
    assert client.get("/items").status_code == 404
    assert client.get("/docs").status_code == 200
    paths = client.get("/openapi.json").json()["paths"]
    assert set(paths["/links"]) == {"get", "post"}
    assert set(paths["/links/{code}"]) == {"get", "delete"}
    assert "get" in paths["/{code}"]
    assert "get" in paths["/health"]


# --- Regression tests for REVIEW.md findings ---


@pytest.mark.parametrize(
    "query",
    ["offset=99999999999999999999", "limit=1&offset=9223372036854775808"],
)
def test_huge_offset_is_422_not_500(client: TestClient, query: str) -> None:
    create(client)
    assert client.get(f"/links?{query}").status_code == 422


def test_max_sqlite_offset_is_accepted(client: TestClient) -> None:
    create(client)
    response = client.get("/links?offset=9223372036854775807")
    assert response.status_code == 200
    assert response.json() == []


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com/a\r\nSet-Cookie: x=1",
        "https://example.com/a\x00b",
        "https://example.com/a\tb",
        "https://example.com/a\x7fb",
    ],
)
def test_control_characters_rejected(client: TestClient, url: str) -> None:
    assert client.post("/links", json={"url": url}).status_code == 422


def test_idn_url_stored_as_punycode_and_matches_location(client: TestClient) -> None:
    link = create(client, url="https://exämple.com/ü?q=ö#frag")
    assert link["url"] == "https://xn--exmple-cua.com/%C3%BC?q=%C3%B6#frag"
    response = client.get(f"/{link['code']}")
    assert response.status_code == 302
    assert response.headers["location"] == link["url"]


def test_idn_url_keeps_port_and_userinfo(client: TestClient) -> None:
    link = create(client, url="http://user@exämple.com:8080/p")
    assert link["url"] == "http://user@xn--exmple-cua.com:8080/p"
    assert client.get(f"/{link['code']}").headers["location"] == link["url"]


def test_url_with_space_matches_location(client: TestClient) -> None:
    link = create(client, url="https://example.com/a b")
    assert link["url"] == "https://example.com/a%20b"
    assert client.get(f"/{link['code']}").headers["location"] == link["url"]


def test_ascii_url_stored_unchanged(client: TestClient) -> None:
    url = "https://example.com/p%20x?a=1&b=[2]#top"
    link = create(client, url=url)
    assert link["url"] == url
    assert client.get(f"/{link['code']}").headers["location"] == url


def test_works_without_lifespan(db_path: Path) -> None:
    test_client = TestClient(create_app(db_path=str(db_path)), follow_redirects=False)
    assert test_client.get("/health").status_code == 200
    code = create(test_client)["code"]
    assert test_client.get(f"/{code}").status_code == 302
    assert test_client.get(f"/links/{code}").json()["clicks"] == 1
    test_client.app.state.repo.close()


# Round 2 (REVIEW.md round 2) regression tests.


@pytest.mark.parametrize(
    "body",
    [
        rb'{"url": "https://example.com/\ud800"}',
        rb'{"url": "https://example.com/x", "code": "\ud800ab"}',
        rb'{"url": "https://example.com/\udfff", "code": "ok-code"}',
    ],
)
def test_lone_surrogate_in_body_is_422_not_500(client: TestClient, body: bytes) -> None:
    response = client.post("/links", content=body, headers={"content-type": "application/json"})
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert isinstance(detail, list) and detail
    assert client.get("/links").json() == []


def test_validation_error_shape_unchanged(client: TestClient) -> None:
    response = client.post("/links", json={"url": "ftp://example.com/"})
    assert response.status_code == 422
    error = response.json()["detail"][0]
    assert error["loc"] == ["body", "url"]
    assert {"type", "loc", "msg", "input"} <= set(error)


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com\foo",
        "https://example.com\@evil.com/",
        "https://example.com/path\with\backslashes",
        "https:example.com",
        "https:/example.com",
        "http:///example.com",
    ],
)
def test_urls_needing_whatwg_repair_are_rejected(client: TestClient, url: str) -> None:
    response = client.post("/links", json={"url": url})
    assert response.status_code == 422, response.text
    assert client.get("/links").json() == []


def test_head_redirects_without_counting_click(client: TestClient) -> None:
    create(client, "https://example.com/head-target", code="head-me")
    response = client.head("/head-me")
    assert response.status_code == 302
    assert response.headers["location"] == "https://example.com/head-target"
    stats = client.get("/links/head-me").json()
    assert stats["clicks"] == 0
    assert stats["last_clicked_at"] is None
    assert client.get("/head-me").status_code == 302
    assert client.get("/links/head-me").json()["clicks"] == 1


def test_head_unknown_code_is_404(client: TestClient) -> None:
    assert client.head("/nope123").status_code == 404
