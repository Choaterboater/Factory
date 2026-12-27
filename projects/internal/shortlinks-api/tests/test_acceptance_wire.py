"""Sentinel acceptance tests for the wire-hardening spec (SPEC AC 1-18).

Written independently of test_wire.py / test_hostguard.py: own raw-socket client, own server
fixture, own inputs. AC 17 is checked against TESTS.md, which QA writes.
"""

import ast
import asyncio
import json
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import tomllib
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import uvicorn
from fastapi.testclient import TestClient
from starlette.middleware.base import BaseHTTPMiddleware

from shortlinks_api import hostguard
from shortlinks_api.main import create_app

ROOT = Path(__file__).resolve().parents[1]
WIRE = ROOT / "tests" / "test_wire.py"
JSON_BODY = b'{"url":"https://example.com/acc"}'
ERR = {"detail": "invalid or missing Host header"}


# --- AC 1-6: packaging, lint, docs ---------------------------------------------------------


def test_ac01_httptools_importable() -> None:
    result = subprocess.run([sys.executable, "-c", "import httptools"], capture_output=True)
    assert result.returncode == 0, result.stderr


def test_ac02_dependencies() -> None:
    deps = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["project"]["dependencies"]
    assert any(d.replace(" ", "").startswith("httptools>=") for d in deps)
    assert any(d.replace(" ", "").startswith("starlette>=1.0.1") for d in deps)
    assert not any("uvicorn[standard]" in d.replace(" ", "") for d in deps)


def test_ac03_ruff_and_compileall() -> None:
    ruff = subprocess.run([sys.executable, "-m", "ruff", "check", "."], cwd=ROOT, capture_output=True)
    assert ruff.returncode == 0, ruff.stdout
    comp = subprocess.run([sys.executable, "-m", "compileall", "-q", "src"], cwd=ROOT, capture_output=True)
    assert comp.returncode == 0, comp.stdout


@pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
def test_ac04_no_existing_test_modified() -> None:
    out = subprocess.run(
        ["git", "diff", "--name-only", "--", "tests/"], cwd=ROOT, capture_output=True, text=True
    )
    assert out.returncode == 0
    assert out.stdout.strip() == ""


def test_ac05_http_parser_constant() -> None:
    code = "from shortlinks_api.main import HTTP_PARSER; assert HTTP_PARSER == 'httptools'"
    assert subprocess.run([sys.executable, "-c", code]).returncode == 0


def test_ac06_run_commands() -> None:
    readme = (ROOT / "README.md").read_text("utf-8")
    assert readme.count("uvicorn shortlinks_api.main:app --http httptools") >= 2
    # No run command left without the parser flag.
    assert not re.search(r"uvicorn shortlinks_api\.main:app(?! --http httptools)", readme)
    project_json = ROOT / ".factory" / "project.json"
    if not project_json.exists():
        pytest.skip(".factory/ is gitignored, absent in a CI checkout")
    assert "--http httptools" in json.loads(project_json.read_text("utf-8"))["commands"]["run"]


# --- AC 7, 10, 18: test_wire.py itself -----------------------------------------------------

ROW_IDS = [
    "bare_lf", "obs_fold", "two_cl", "cl_te", "chunk_ext", "no_host", "space_colon", "two_host",
    "abs_no_host", "host_path", "host_at", "host_space", "host_badv6", "host_bigport",
    "chunk_ext_ctl", "chunk_ext_empty", "chunk_size_sp", "http10_no_host", "empty_host",
    "host_port_ok", "host_v6_ok",
]  # fmt: skip


def test_ac07_collected_ids_cover_every_row_for_both_parsers() -> None:
    out = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", "tests/test_wire.py"],
        cwd=ROOT, capture_output=True, text=True,
    )  # fmt: skip
    assert out.returncode == 0, out.stdout
    for parser in ("httptools", "h11"):
        for row in ROW_IDS:
            assert f"[{parser}-{row}]" in out.stdout, (parser, row)


def test_ac07_wire_suite_passes_under_30s() -> None:
    start = time.monotonic()
    out = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/test_wire.py"],
        cwd=ROOT, capture_output=True, text=True, timeout=120,
    )  # fmt: skip
    elapsed = time.monotonic() - start
    assert out.returncode == 0, out.stdout[-3000:]
    assert elapsed < 30, elapsed


def test_ac10_no_hardcoded_server_port() -> None:
    source = WIRE.read_text("utf-8")
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "Config":
            ports = [kw.value for kw in node.keywords if kw.arg == "port"]
            assert len(ports) == 1
            assert isinstance(ports[0], ast.Constant) and ports[0].value == 0
    for line in source.splitlines():
        if "8765" in line or "8000" in line:
            assert "Config" not in line and "port=" not in line, line


def test_ac18_docstring_credit() -> None:
    doc = ast.get_docstring(ast.parse(WIRE.read_text("utf-8"))) or ""
    assert "davidfowl/wirelab" in doc
    assert "method only" in doc


# --- AC 8, 9, 15: real sockets, own client -------------------------------------------------


def raw(port: int, data: bytes, timeout: float = 2.0) -> tuple[list[int], bool, list[bytes]]:
    """Own minimal HTTP/1.1 response reader (status, Content-Length body, close detection)."""
    buf, statuses, bodies, closed = b"", [], [], False
    deadline = time.monotonic() + timeout
    with socket.create_connection(("127.0.0.1", port), timeout=timeout) as sock:
        sock.sendall(data)
        while time.monotonic() < deadline:
            sock.settimeout(0.4 if statuses and not buf else max(deadline - time.monotonic(), 0.01))
            try:
                chunk = sock.recv(4096)
            except TimeoutError:
                break
            except OSError:
                closed = True
                break
            if not chunk:
                closed = True
                break
            buf += chunk
            while (end := buf.find(b"\r\n\r\n")) != -1:
                head = buf[:end].decode("latin-1")
                m = re.search(r"(?im)^content-length:\s*(\d+)", head)
                n = int(m.group(1)) if m else 0
                if len(buf) < end + 4 + n:
                    break
                statuses.append(int(head.split(" ")[1]))
                bodies.append(buf[end + 4 : end + 4 + n])
                buf = buf[end + 4 + n :]
    return statuses, closed, bodies


@pytest.fixture(scope="module", params=["httptools", "h11"])
def server(
    request: pytest.FixtureRequest,
    tmp_path_factory: pytest.TempPathFactory,
) -> Iterator[tuple[str, int]]:
    mp = pytest.MonkeyPatch()
    mp.delenv("SHORTLINKS_BASE_URL", raising=False)
    app = create_app(db_path=str(tmp_path_factory.mktemp("acc") / "acc.db"))
    srv = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=0, http=request.param, log_level="critical")
    )
    thread = threading.Thread(target=srv.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 5
    while not srv.started:
        assert time.monotonic() < deadline and thread.is_alive(), "server did not start"
        time.sleep(0.02)
    try:
        yield request.param, srv.servers[0].sockets[0].getsockname()[1]
    finally:
        srv.should_exit = True
        thread.join(10)
        mp.undo()


CHUNKED = (
    b"POST /links HTTP/1.1\r\nHost: a\r\nContent-Type: application/json\r\n"
    b"Transfer-Encoding: chunked\r\n\r\n"
)
SPOT = {
    "no_host": b"GET /health HTTP/1.1\r\n\r\n",
    "chunk_ext": CHUNKED + b"2;foo=bar\r\n{}\r\n0\r\n\r\n",
    "cl_te": (
        b"POST /links HTTP/1.1\r\nHost: a\r\nContent-Type: application/json\r\n"
        b"Content-Length: 4\r\nTransfer-Encoding: chunked\r\n\r\n2\r\n{}\r\n0\r\n\r\n"
        b"GET /health HTTP/1.1\r\nHost: a\r\n\r\n"
    ),
    "empty_host": b"GET /health HTTP/1.1\r\nHost:\r\n\r\n",
    "lower_host_dup": b"GET /health HTTP/1.1\r\nhost: a\r\nHOST: a\r\n\r\n",
    "host_ctl": b"GET /health HTTP/1.1\r\nHost: a\x7f\r\n\r\n",
}
EXPECT = {
    "httptools": {
        "no_host": ([400], True),
        "chunk_ext": ([422], False),
        "cl_te": ([400], True),
        "empty_host": ([200], False),
        "lower_host_dup": ([400], True),
        "host_ctl": ([400], True),
    },
    # AC 9 spot check: h11 keeps the CL+TE connection open (RFC 9112 §6.3 gap, documented).
    "h11": {"cl_te": ([422, 200], False), "no_host": ([400], True)},
}


@pytest.mark.parametrize("row", list(SPOT))
def test_ac08_ac09_spot_checks(server: tuple[str, int], row: str) -> None:
    parser, port = server
    if row not in EXPECT[parser]:
        pytest.skip(f"{row} not pinned for {parser}")
    statuses, closed, _ = raw(port, SPOT[row])
    assert (statuses, closed) == EXPECT[parser][row]


def test_ac08_ac09_wire_tables_match_spec() -> None:
    """test_wire.py's tables equal SPEC F3 cell for cell, and test_wire asserts both fields."""
    import test_wire as tw  # type: ignore[import-not-found]

    r, ok = ([400], True), ([200], False)
    spec_httptools = {k: r for k in ROW_IDS} | {
        "chunk_ext": ([422], False), "http10_no_host": ([200], True),
        "empty_host": ok, "host_port_ok": ok, "host_v6_ok": ok,
    }  # fmt: skip
    gap = ([422], False)
    spec_h11 = dict(spec_httptools) | {
        "bare_lf": ok, "obs_fold": ok, "cl_te": ([422, 200], False),
        "chunk_ext_ctl": gap, "chunk_ext_empty": gap, "chunk_size_sp": gap,
    }  # fmt: skip
    assert tw.expected_table("httptools") == spec_httptools
    assert tw.expected_table("h11") == spec_h11
    src = WIRE.read_text("utf-8")
    assert "§6.3" in src and '"cl_te": ([422, 200], False)' in src


def test_ac15_post_201_reflects_host(server: tuple[str, int]) -> None:
    parser, port = server
    if parser != "httptools":
        pytest.skip("AC 15 is for the shipped parser")
    req = (
        b"POST /links HTTP/1.1\r\nHost: a\r\nContent-Type: application/json\r\n"
        b"Content-Length: " + str(len(JSON_BODY)).encode() + b"\r\n\r\n" + JSON_BODY
    )
    statuses, closed, bodies = raw(port, req)
    assert statuses == [201] and closed is False
    assert json.loads(bodies[0])["short_url"].startswith("http://a/")


# --- AC 11-14: guard unit / ASGI level -----------------------------------------------------

AC11_VALID = [
    b"", b"a", b"testserver", b"localhost:8000", b"10.0.0.1:0", b"[::1]", b"[::1]:65535",
    b"go.internal", b"a%20b",
]  # fmt: skip
AC11_INVALID = [
    b"a b", b"a/b", b"a?b", b"a#b", b"x@a", b"[::1", b"[zz]", b"a:99999", b"a:", b"a:123456",
    b"a\tb", b"a\x01", "é.example".encode(),
]  # fmt: skip


def test_ac11_hostguard_module_covers_list() -> None:
    import test_hostguard as th  # type: ignore[import-not-found]

    assert set(AC11_VALID) <= set(th.VALID)
    assert set(AC11_INVALID) <= set(th.INVALID)


@pytest.mark.parametrize("value", AC11_VALID, ids=repr)
def test_ac11_valid(value: bytes) -> None:
    assert hostguard.is_valid_host(value) is True


@pytest.mark.parametrize(
    "value", AC11_INVALID + [b"a:65536", b"a\r", b"\x00", b"[::1]]", b"a:\xd9\xa1"], ids=repr
)
def test_ac11_invalid(value: bytes) -> None:
    assert hostguard.is_valid_host(value) is False


@pytest.fixture
def tc(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.delenv("SHORTLINKS_BASE_URL", raising=False)
    with TestClient(create_app(db_path=str(tmp_path / "t.db"))) as client:
        yield client


def test_ac12_testclient(tc: TestClient) -> None:
    bad = tc.get("/health", headers={"host": "evil.example/abc?x="})
    assert bad.status_code == 400
    assert bad.json() == ERR
    assert bad.headers["connection"].lower() == "close"
    assert tc.get("/health", headers={"host": "localhost:8000"}).status_code == 200


def _scope(version: str, path: str = "/health", headers: list[Any] | None = None) -> dict:
    return {
        "type": "http", "asgi": {"version": "3.0"}, "http_version": version, "method": "GET",
        "scheme": "http", "path": path, "raw_path": path.encode(), "root_path": "",
        "query_string": b"", "headers": headers or [], "client": ("127.0.0.1", 1),
        "server": ("127.0.0.1", 80),
    }  # fmt: skip


def _call(app: Any, scope: dict) -> list[dict]:
    sent: list[dict] = []

    async def receive() -> dict:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(msg: dict) -> None:
        sent.append(msg)

    asyncio.run(app(scope, receive, send))
    return sent


def test_ac13_asgi_scope(tmp_path: Path) -> None:
    app = create_app(db_path=str(tmp_path / "s.db"))
    hits: list[int] = []

    @app.get("/acc/probe")
    def probe() -> dict:
        hits.append(1)
        return {}

    sent = _call(app, _scope("1.1", "/acc/probe"))
    assert [m["status"] for m in sent if m["type"] == "http.response.start"] == [400]
    assert hits == []
    sent = _call(app, _scope("1.0"))
    assert [m["status"] for m in sent if m["type"] == "http.response.start"] == [200]


def test_ac13_lifespan_passthrough() -> None:
    calls: list[str] = []
    sent: list[dict] = []

    async def stub(scope: Any, receive: Any, send: Any) -> None:
        calls.append(scope["type"])

    async def receive() -> dict:
        return {"type": "lifespan.startup"}

    async def send(msg: dict) -> None:
        sent.append(msg)

    asyncio.run(hostguard.HostGuardMiddleware(stub)({"type": "lifespan"}, receive, send))
    assert calls == ["lifespan"]
    assert sent == []


def test_ac14_not_base_http_middleware() -> None:
    assert not issubclass(hostguard.HostGuardMiddleware, BaseHTTPMiddleware)


# --- AC 16, 17: docs -----------------------------------------------------------------------


def test_ac16_readme_wire_section() -> None:
    readme = (ROOT / "README.md").read_text("utf-8")
    assert re.search(r"(?m)^#+ Wire hardening", readme)
    assert "SHORTLINKS_BASE_URL must be set" in readme
    assert "python -m pytest -q tests/test_wire.py" in readme


def test_ac17_break_it_section() -> None:
    text = (ROOT / "TESTS.md").read_text("utf-8")
    assert "## Break-it check (wire)" in text
    section = text.split("## Break-it check (wire)", 1)[1]
    rows = re.findall(r"(?m)^\| ([a-e]) \|(.*)$", section)
    assert [r[0] for r in rows] == list("abcde")
    for _, rest in rows:
        assert re.search(r"\d+ failed", rest), rest
        assert "test_" in rest, rest
