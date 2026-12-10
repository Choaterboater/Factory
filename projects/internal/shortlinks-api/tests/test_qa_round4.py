"""QA round 4 (Sentinel): independent checks of the round-3 fixes (non-finite numbers, HEAD)."""

import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from shortlinks_api.main import create_app

JSON = {"content-type": "application/json"}


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.delenv("SHORTLINKS_BASE_URL", raising=False)
    app = create_app(db_path=str(tmp_path / "qa4.db"))
    with TestClient(app, follow_redirects=False, raise_server_exceptions=False) as test_client:
        yield test_client


def strict_json(text: str) -> object:
    def refuse(token: str) -> object:
        raise AssertionError(f"non-standard JSON token {token!r} in response")

    return json.loads(text, parse_constant=refuse)


@pytest.mark.parametrize(
    "body",
    [
        b"NaN",
        b"Infinity",
        b"1e999",
        b"[NaN, -Infinity]",
        b'{"url": "https://e.com", "code": NaN}',
        b'{"url": [1e999, "x"], "code": {"a": NaN}}',
        b'{"url": -1e999}',
        b'{"url": "https://e.com/' + b"a" * 3000 + b'", "code": 1e999}',
    ],
)
def test_non_finite_bodies_give_strict_422(client: TestClient, body: bytes) -> None:
    response = client.post("/links", content=body, headers=JSON)
    assert response.status_code == 422, response.text
    detail = strict_json(response.text)["detail"]  # type: ignore[index]
    assert isinstance(detail, list) and detail
    assert client.get("/links").json() == []


@pytest.mark.parametrize("body", [b'{"url": 1e308}', b'{"url": -0.0}', b'{"url": 12345}'])
def test_finite_numbers_still_echoed_as_numbers(client: TestClient, body: bytes) -> None:
    response = client.post("/links", content=body, headers=JSON)
    assert response.status_code == 422
    assert isinstance(strict_json(response.text)["detail"][0]["input"], float | int)  # type: ignore[index]


def test_huge_integer_body_is_client_error_not_500(client: TestClient) -> None:
    body = b'{"url": 1' + b"0" * 5000 + b"}"
    assert client.post("/links", content=body, headers=JSON).status_code in (400, 422)


def test_nan_in_ignored_field_still_creates(client: TestClient) -> None:
    body = b'{"url": "https://example.com/n", "extra": NaN}'
    response = client.post("/links", content=body, headers=JSON)
    assert response.status_code == 201
    assert response.json()["url"] == "https://example.com/n"


@pytest.mark.parametrize("path", ["/health", "/docs", "/redoc", "/openapi.json"])
def test_head_on_fixed_get_routes_is_200(client: TestClient, path: str) -> None:
    assert client.head(path).status_code == 200


def test_head_links_405_and_case_variants_are_plain_lookups(client: TestClient) -> None:
    response = client.head("/links")
    assert response.status_code == 405
    assert {m.strip() for m in response.headers["allow"].split(",")} == {"GET", "POST"}
    # Reserved check is exact-path only; case variants are ordinary (unknown) codes.
    assert client.head("/Links").status_code == 404
    assert client.head("/HEALTH").status_code == 404


def test_head_does_not_count_but_get_does(client: TestClient) -> None:
    code = client.post("/links", json={"url": "https://example.com/c"}).json()["code"]
    for _ in range(3):
        assert client.head(f"/{code}").status_code == 302
    assert client.get(f"/{code}").status_code == 302
    stats = client.get(f"/links/{code}").json()
    assert stats["clicks"] == 1 and stats["last_clicked_at"] is not None


@pytest.mark.parametrize("method", ["PUT", "PATCH", "OPTIONS"])
@pytest.mark.parametrize("path", ["/health", "/links", "/abc1234"])
def test_other_methods_still_405(client: TestClient, method: str, path: str) -> None:
    assert client.request(method, path).status_code == 405
