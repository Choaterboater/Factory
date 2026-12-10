"""Independent acceptance tests: one test per SPEC.md acceptance criterion (QA, Sentinel)."""

import re
import subprocess
import sys
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from shortlinks_api.main import create_app

ROOT = Path(__file__).resolve().parents[1]
LINK_KEYS = {"code", "url", "short_url", "clicks", "created_at", "last_clicked_at"}


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.delenv("SHORTLINKS_BASE_URL", raising=False)
    monkeypatch.delenv("SHORTLINKS_DB_PATH", raising=False)
    app = create_app(db_path=str(tmp_path / "ac.db"))
    with TestClient(app, follow_redirects=False) as c:
        yield c


def _new(client: TestClient, url: str = "https://example.com/a", **kw: str) -> dict:
    r = client.post("/links", json={"url": url, **kw})
    assert r.status_code == 201, r.text
    return r.json()


def test_ac01_lint_and_compile() -> None:
    lint = subprocess.run([sys.executable, "-m", "ruff", "check", "."], cwd=ROOT,
                          capture_output=True, text=True)
    assert lint.returncode == 0, lint.stdout + lint.stderr
    comp = subprocess.run([sys.executable, "-m", "compileall", "-q", "src"], cwd=ROOT,
                          capture_output=True, text=True)
    assert comp.returncode == 0, comp.stdout + comp.stderr


def test_ac02_health(client: TestClient) -> None:
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "version": "0.1.0"}


def test_ac03_create_random(client: TestClient) -> None:
    r = client.post("/links", json={"url": "https://example.com/a"})
    assert r.status_code == 201
    body = r.json()
    assert set(body) == LINK_KEYS
    assert re.fullmatch(r"^[A-Za-z0-9]{7}$", body["code"])
    assert body["clicks"] == 0
    assert body["last_clicked_at"] is None
    assert body["url"] == "https://example.com/a"


@pytest.mark.parametrize("base", [None, "https://go.internal", "https://go.internal/",
                                  "https://go.internal/s"])
def test_ac04_short_url(base: str | None, tmp_path: Path,
                        monkeypatch: pytest.MonkeyPatch) -> None:
    if base is None:
        monkeypatch.delenv("SHORTLINKS_BASE_URL", raising=False)
    else:
        monkeypatch.setenv("SHORTLINKS_BASE_URL", base)
    with TestClient(create_app(db_path=str(tmp_path / "b.db"))) as c:
        link = _new(c)
        listed = c.get("/links").json()[0]
        got = c.get(f"/links/{link['code']}").json()
    expected_base = "http://testserver" if base is None else base.rstrip("/")
    expected = f"{expected_base}/{link['code']}"
    assert link["short_url"] == expected
    assert listed["short_url"] == expected
    assert got["short_url"] == expected
    assert "//" not in expected.split("://", 1)[1]


def test_ac05_custom_code(client: TestClient) -> None:
    r = client.post("/links", json={"url": "https://example.com", "code": "docs-home"})
    assert r.status_code == 201
    assert r.json()["code"] == "docs-home"


def test_ac06_duplicate_code_409(client: TestClient) -> None:
    _new(client, "https://example.com", code="docs-home")
    r = client.post("/links", json={"url": "https://example.com", "code": "docs-home"})
    assert r.status_code == 409


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"code": "abc"},
        {"url": "not a url"},
        {"url": "ftp://example.com"},
        {"url": "https://example.com/" + "x" * 2040},  # 2060 chars
        {"url": "https://example.com", "code": "ab"},
        {"url": "https://example.com", "code": "a" * 33},
        {"url": "https://example.com", "code": "bad code!"},
        {"url": "https://example.com", "code": "links"},
        {"url": "https://example.com", "code": "health"},
        {"url": "https://example.com", "code": "docs"},
        {"url": "https://example.com", "code": "redoc"},
        {"url": "https://example.com", "code": "openapi.json"},
        {"url": 123},
        {"url": "javascript:alert(1)"},
    ],
)
def test_ac07_validation_422(client: TestClient, payload: dict) -> None:
    assert client.post("/links", json=payload).status_code == 422


def test_ac07_boundaries_accepted(client: TestClient) -> None:
    url = "https://example.com/" + "x" * (2048 - len("https://example.com/"))
    assert len(url) == 2048
    assert _new(client, url)["url"] == url
    assert _new(client, "http://example.com", code="abc")["code"] == "abc"
    assert _new(client, "http://example.com", code="A" * 32)["code"] == "A" * 32
    assert _new(client, "http://example.com", code="a_b-C")["code"] == "a_b-C"


def test_ac08_fifty_distinct(client: TestClient) -> None:
    codes = [_new(client, f"https://example.com/{i}")["code"] for i in range(50)]
    assert len(set(codes)) == 50
    assert all(re.fullmatch(r"[A-Za-z0-9]{7}", c) for c in codes)


def test_ac09_redirect_302(client: TestClient) -> None:
    url = "https://example.com/path?x=1&y=two#frag"
    code = _new(client, url)["code"]
    r = client.get(f"/{code}")
    assert r.status_code == 302
    assert r.headers["location"] == url


def test_ac10_click_counting(client: TestClient) -> None:
    a = _new(client)["code"]
    b = _new(client, "https://example.com/b")["code"]
    for _ in range(3):
        assert client.get(f"/{a}").status_code == 302
    stats = client.get(f"/links/{a}").json()
    assert stats["clicks"] == 3
    assert stats["last_clicked_at"] is not None
    other = client.get(f"/links/{b}").json()
    assert other["clicks"] == 0
    assert other["last_clicked_at"] is None


def test_ac11_inspect_does_not_count(client: TestClient) -> None:
    code = _new(client)["code"]
    client.get(f"/{code}")
    r1 = client.get(f"/links/{code}")
    r2 = client.get(f"/links/{code}")
    assert r1.status_code == r2.status_code == 200
    assert set(r1.json()) == LINK_KEYS
    assert r1.json()["clicks"] == r2.json()["clicks"] == 1


def test_ac12_unknown_404(client: TestClient) -> None:
    for path in ("/nope123", "/links/nope123"):
        r = client.get(path)
        assert r.status_code == 404
        assert r.headers["content-type"].startswith("application/json")
        assert "detail" in r.json()


def test_ac13_list_and_pagination(client: TestClient) -> None:
    codes = [_new(client, f"https://example.com/{i}")["code"] for i in range(4)]
    r = client.get("/links")
    assert r.status_code == 200
    listed = r.json()
    assert isinstance(listed, list)
    assert all(set(item) == LINK_KEYS for item in listed)
    assert [x["code"] for x in listed] == codes[::-1]
    page = client.get("/links?limit=1&offset=1").json()
    assert [x["code"] for x in page] == [codes[-2]]
    assert client.get("/links?limit=0").status_code == 422
    assert client.get("/links?limit=101").status_code == 422
    assert client.get("/links?offset=-1").status_code == 422
    assert client.get("/links?limit=100").status_code == 200


def test_ac13_default_limit_50(client: TestClient) -> None:
    for i in range(55):
        _new(client, f"https://example.com/{i}")
    assert len(client.get("/links").json()) == 50


def test_ac14_delete(client: TestClient) -> None:
    code = _new(client)["code"]
    r = client.delete(f"/links/{code}")
    assert r.status_code == 204
    assert client.get(f"/{code}").status_code == 404
    assert client.get(f"/links/{code}").status_code == 404
    assert client.delete(f"/links/{code}").status_code == 404


def test_ac15_persistence(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db = tmp_path / "persist.db"
    monkeypatch.setenv("SHORTLINKS_DB_PATH", str(db))
    monkeypatch.delenv("SHORTLINKS_BASE_URL", raising=False)
    with TestClient(create_app(), follow_redirects=False) as c:
        code = _new(c)["code"]
        assert c.get(f"/{code}").status_code == 302
    assert db.exists()
    with TestClient(create_app(), follow_redirects=False) as c:
        r = c.get(f"/links/{code}")
    assert r.status_code == 200
    assert r.json()["clicks"] == 1


def test_ac16_concurrent_clicks(client: TestClient) -> None:
    code = _new(client)["code"]
    with ThreadPoolExecutor(max_workers=20) as pool:
        results = list(pool.map(lambda _: client.get(f"/{code}").status_code, range(20)))
    assert results == [302] * 20
    assert client.get(f"/links/{code}").json()["clicks"] == 20


def test_ac16_concurrent_clicks_two_repos_same_file(tmp_path: Path) -> None:
    """Two app instances on one SQLite file (e.g. two workers) must not lose clicks."""
    db = str(tmp_path / "shared.db")
    with TestClient(create_app(db_path=db), follow_redirects=False) as c1, \
         TestClient(create_app(db_path=db), follow_redirects=False) as c2:
        code = _new(c1)["code"]
        clients = [c1, c2] * 10
        with ThreadPoolExecutor(max_workers=20) as pool:
            results = list(pool.map(lambda c: c.get(f"/{code}").status_code, clients))
        assert results == [302] * 20
        assert c1.get(f"/links/{code}").json()["clicks"] == 20


def test_ac17_routes_and_docs(client: TestClient) -> None:
    assert client.get("/items").status_code == 404
    assert client.get("/docs").status_code == 200
    paths = client.get("/openapi.json").json()["paths"]
    assert "post" in paths["/links"] and "get" in paths["/links"]
    assert "get" in paths["/links/{code}"] and "delete" in paths["/links/{code}"]
    assert "get" in paths["/{code}"]
    assert "get" in paths["/health"]
    assert not any(p.startswith("/items") for p in paths)
    assert "201" in paths["/links"]["post"]["responses"]
    assert "204" in paths["/links/{code}"]["delete"]["responses"]
    assert "302" in paths["/{code}"]["get"]["responses"]


def test_ac18_gitignore_and_readme() -> None:
    gi = (ROOT / ".gitignore").read_text().splitlines()
    assert "*.db" in gi
    tracked = subprocess.run(["git", "ls-files", "--others", "--cached", "--exclude-standard"],
                             cwd=ROOT, capture_output=True, text=True).stdout.splitlines()
    assert not [f for f in tracked if f.endswith((".db", ".env"))], tracked
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "uvicorn shortlinks_api.main:app" in readme
    for var in ("SHORTLINKS_DB_PATH", "SHORTLINKS_BASE_URL"):
        assert var in readme
    for frag in ("curl http://localhost:8000/health", "curl -X POST http://localhost:8000/links",
                 "curl -i http://localhost:8000/docs-home", "curl http://localhost:8000/links/",
                 'curl "http://localhost:8000/links?', "curl -X DELETE"):
        assert frag in readme, frag
