import pytest
from fastapi.testclient import TestClient

from spam_filter_into_scanner import main
from spam_filter_into_scanner.store import ItemStore


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(main, "store", ItemStore())
    return TestClient(main.app)


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_item_lifecycle(client):
    created = client.post("/items", json={"name": "first", "notes": "hello"})
    assert created.status_code == 201
    item = created.json()
    assert item == {"id": 1, "name": "first", "notes": "hello"}

    assert client.get("/items").json() == [item]
    assert client.get(f"/items/{item['id']}").json() == item
    assert client.delete(f"/items/{item['id']}").status_code == 204
    assert client.get(f"/items/{item['id']}").status_code == 404


def test_validation_error(client):
    assert client.post("/items", json={"name": ""}).status_code == 422
