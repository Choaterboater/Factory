"""QA regression tests for REVIEW.md round 1 findings (Sentinel). Independent of the builder's tests."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from shortlinks_api.main import create_app

MAX_SQLITE_INT = 2**63 - 1


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.delenv("SHORTLINKS_BASE_URL", raising=False)
    monkeypatch.delenv("SHORTLINKS_DB_PATH", raising=False)
    with TestClient(create_app(db_path=str(tmp_path / "qa.db")), follow_redirects=False) as c:
        yield c


def _roundtrip(client: TestClient, url: str) -> tuple[dict, str]:
    r = client.post("/links", json={"url": url})
    assert r.status_code == 201, r.text
    link = r.json()
    g = client.get(f"/{link['code']}")
    assert g.status_code == 302
    stored = client.get(f"/links/{link['code']}").json()["url"]
    assert stored == link["url"]
    return link, g.headers["location"]


# Review item 1: huge integers must give 422, never 500.
@pytest.mark.parametrize("query", [
    f"offset={MAX_SQLITE_INT + 1}",
    "offset=99999999999999999999",
    "limit=1&offset=18446744073709551616",
    "limit=99999999999999999999",
    f"limit=-{MAX_SQLITE_INT + 2}",
    "offset=-1",
    "offset=1e3",
])
def test_huge_or_bad_pagination_is_422(client: TestClient, query: str) -> None:
    r = client.get(f"/links?{query}")
    assert r.status_code == 422, (query, r.status_code, r.text)
    assert "detail" in r.json()


def test_offset_at_sqlite_max_is_ok(client: TestClient) -> None:
    client.post("/links", json={"url": "https://example.org/x"})
    r = client.get(f"/links?offset={MAX_SQLITE_INT}")
    assert r.status_code == 200
    assert r.json() == []


# Review item 2: stored URL must equal Location; IDN must become punycode; no control chars.
@pytest.mark.parametrize(("url", "expected"), [
    ("https://münchen.example/straße", "https://xn--mnchen-3ya.example/stra%C3%9Fe"),
    ("https://例え.テスト/", "https://xn--r8jz45g.xn--zckzah/"),
    ("https://bob:s3cret@bücher.de:8443/p?q=ä#frag",
     "https://bob:s3cret@xn--bcher-kva.de:8443/p?q=%C3%A4#frag"),
    ("https://example.org/a b", "https://example.org/a%20b"),
    ("https://example.org/?x=<y>&z=\"q\"", "https://example.org/?x=%3Cy%3E&z=%22q%22"),
])
def test_non_ascii_and_unsafe_urls_match_location(client: TestClient, url: str,
                                                  expected: str) -> None:
    link, location = _roundtrip(client, url)
    assert link["url"] == expected
    assert location == expected


@pytest.mark.parametrize("url", [
    "https://example.org/path?a=1&b=two#sec",
    "https://example.org/already%20encoded/%E2%9C%93",
    "https://example.org/100%",
    "https://[2001:db8::1]:8080/v6",
    "http://localhost:8000/x",
    "https://xn--mnchen-3ya.example/",
])
def test_ascii_urls_stored_byte_for_byte(client: TestClient, url: str) -> None:
    link, location = _roundtrip(client, url)
    assert link["url"] == url
    assert location == url


@pytest.mark.parametrize("bad", [
    "https://example.org/a\r\nSet-Cookie: x=1",
    "https://example.org/a\nb",
    "https://example.org/a\tb",
    "https://example.org/a\x00b",
    "https://example.org/a\x7fb",
    "https://example.org/a\x9bb",
    "https://example.org/a\x08b",
])
def test_control_characters_rejected(client: TestClient, bad: str) -> None:
    r = client.post("/links", json={"url": bad})
    assert r.status_code == 422, (bad, r.text)
    assert client.get("/links").json() == []


def test_encoded_length_limit(client: TestClient) -> None:
    # 1001 chars before encoding, about 4000 after: must be rejected, not truncated.
    url = "https://example.org/" + "é" * 981
    assert len(url) <= 2048
    assert client.post("/links", json={"url": url}).status_code == 422
    # Exactly 2048 after encoding is accepted.
    prefix = "https://example.org/"
    ok = prefix + "é" * ((2048 - len(prefix)) // 6) + "a" * ((2048 - len(prefix)) % 6)
    link, location = _roundtrip(client, ok)
    assert len(link["url"]) == 2048
    assert location == link["url"]


# Review item 3: the app must work even when the lifespan has not run.
def test_works_without_lifespan(tmp_path: Path) -> None:
    c = TestClient(create_app(db_path=str(tmp_path / "nolife.db")), follow_redirects=False)
    assert c.get("/health").status_code == 200
    code = c.post("/links", json={"url": "https://example.org/n"}).json()["code"]
    assert c.get(f"/{code}").headers["location"] == "https://example.org/n"
    assert c.get(f"/links/{code}").json()["clicks"] == 1


def test_restart_after_lifespan_shutdown(tmp_path: Path) -> None:
    app = create_app(db_path=str(tmp_path / "re.db"))
    with TestClient(app, follow_redirects=False) as c:
        code = c.post("/links", json={"url": "https://example.org/r"}).json()["code"]
        c.get(f"/{code}")
    with TestClient(app, follow_redirects=False) as c:
        assert c.get(f"/links/{code}").json()["clicks"] == 1
