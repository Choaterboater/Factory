"""Regression tests for the round-3 review findings (REVIEW.md items 1 and 2)."""

import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from shortlinks_api.main import create_app


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.delenv("SHORTLINKS_BASE_URL", raising=False)
    app = create_app(db_path=str(tmp_path / "links.db"))
    with TestClient(app, follow_redirects=False, raise_server_exceptions=False) as test_client:
        yield test_client


@pytest.mark.parametrize(
    "body",
    [
        b'{"url": NaN}',
        b'{"url": 1e999}',
        b'{"url": "https://e.com", "code": Infinity}',
        b'{"code": -Infinity}',
        b'{"url": [NaN, {"x": -1e999}]}',
    ],
)
def test_non_finite_numbers_in_body_give_422(client: TestClient, body: bytes) -> None:
    response = client.post("/links", content=body, headers={"content-type": "application/json"})
    assert response.status_code == 422, response.text
    # Strict JSON: the response must not contain the non-standard NaN/Infinity tokens.
    detail = json.loads(response.text, parse_constant=lambda token: pytest.fail(token))["detail"]
    assert isinstance(detail, list) and detail


def test_head_health_is_200(client: TestClient) -> None:
    response = client.head("/health")
    assert response.status_code == 200
    assert response.content == b""


def test_head_links_is_405_with_allow(client: TestClient) -> None:
    response = client.head("/links")
    assert response.status_code == 405
    assert set(response.headers["allow"].replace(" ", "").split(",")) == {"GET", "POST"}


def test_head_on_a_link_still_redirects_without_counting(client: TestClient) -> None:
    client.post("/links", json={"url": "https://example.com/h", "code": "head-me"})
    response = client.head("/head-me")
    assert response.status_code == 302
    assert response.headers["location"] == "https://example.com/h"
    assert client.get("/links/head-me").json()["clicks"] == 0
    assert client.head("/nope123").status_code == 404
