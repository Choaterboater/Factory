"""Raw-socket HTTP/1.1 conformance table for the real app under uvicorn (SPEC F3).

Each row sends hand-written bytes over a TCP socket to the app served by uvicorn on a free port.
The test pins the status codes and whether the server closed the connection afterwards, so a
uvicorn, httptools or h11 upgrade that loosens parsing fails a test here.

TestClient cannot replace these tests: it hands the ASGI app an already-parsed scope (it never
runs uvicorn's HTTP parser) and always sends ``Host: testserver``. Bare LF, obs-fold, duplicate
Content-Length, smuggling-shaped framing and a missing Host only exist on the wire.

The method (a fixed list of malformed raw requests with pinned outcomes) comes from
davidfowl/wirelab. That repository has no licence, so we took the method only: no code or
vectors were copied. Every vector below is ours.

``HTTP_PARSER`` (httptools) is the parser we ship; its table is the contract. The h11 table
documents h11's known gaps, each commented with the RFC 9112 rule it breaks; they live inside the
parser, where no ASGI middleware can reach.
"""

import json
import os
import socket
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
import uvicorn

from shortlinks_api.main import HTTP_PARSER, create_app

PARSERS = ("httptools", "h11")
BODY = b'{"url":"https://example.com/x"}'
CHUNKED_HEAD = (
    b"POST /links HTTP/1.1\r\nHost: a\r\nContent-Type: application/json\r\n"
    b"Transfer-Encoding: chunked\r\n\r\n"
)


def host_row(value: bytes) -> bytes:
    return b"GET /health HTTP/1.1\r\nHost: " + value + b"\r\n\r\n"


VECTORS: dict[str, bytes] = {
    "bare_lf": b"GET /health HTTP/1.1\nHost: a\n\n",
    "obs_fold": b"GET /health HTTP/1.1\r\nHost: a\r\nX-A: b\r\n c\r\n\r\n",
    "two_cl": (
        b"POST /links HTTP/1.1\r\nHost: a\r\nContent-Type: application/json\r\n"
        b"Content-Length: " + str(len(BODY)).encode() + b"\r\nContent-Length: 5\r\n\r\n" + BODY
    ),
    "cl_te": (
        b"POST /links HTTP/1.1\r\nHost: a\r\nContent-Type: application/json\r\n"
        b"Content-Length: 4\r\nTransfer-Encoding: chunked\r\n\r\n"
        b"2\r\n{}\r\n0\r\n\r\n"
        b"GET /health HTTP/1.1\r\nHost: a\r\n\r\n"
    ),
    "chunk_ext": CHUNKED_HEAD + b"2;foo=bar\r\n{}\r\n0\r\n\r\n",
    "no_host": b"GET /health HTTP/1.1\r\n\r\n",
    "space_colon": b"GET /health HTTP/1.1\r\nHost : a\r\n\r\n",
    "two_host": b"GET /health HTTP/1.1\r\nHost: a\r\nHost: b\r\n\r\n",
    "abs_no_host": b"GET http://a/health HTTP/1.1\r\n\r\n",
    "host_path": host_row(b"evil.example/abc?x="),
    "host_at": host_row(b"x@evil.example"),
    "host_space": host_row(b"a b"),
    "host_badv6": host_row(b"[::1"),
    "host_bigport": host_row(b"good:99999"),
    "chunk_ext_ctl": CHUNKED_HEAD + b"2;foo=\x01\r\n{}\r\n0\r\n\r\n",
    "chunk_ext_empty": CHUNKED_HEAD + b"2;\r\n{}\r\n0\r\n\r\n",
    "chunk_size_sp": CHUNKED_HEAD + b"2 \r\n{}\r\n0\r\n\r\n",
    "http10_no_host": b"GET /health HTTP/1.0\r\n\r\n",
    "empty_host": b"GET /health HTTP/1.1\r\nHost:\r\n\r\n",
    "host_port_ok": host_row(b"localhost:8000"),
    "host_v6_ok": host_row(b"[::1]:8000"),
}

Expected = tuple[list[int], bool]  # (statuses, closed)

REJECT: Expected = ([400], True)
OK_OPEN: Expected = ([200], False)

# The contract for the parser we ship (HTTP_PARSER). Measured under httptools 0.9.
SHIPPED_TABLE: dict[str, Expected] = {
    "bare_lf": REJECT,
    "obs_fold": REJECT,
    "two_cl": REJECT,
    "cl_te": REJECT,
    # RFC 9112 §7.1.1: unrecognised chunk extensions are ignored; `{}` then fails validation.
    "chunk_ext": ([422], False),
    "no_host": REJECT,
    "space_colon": REJECT,
    "two_host": REJECT,
    "abs_no_host": REJECT,
    "host_path": REJECT,
    "host_at": REJECT,
    "host_space": REJECT,
    "host_badv6": REJECT,
    "host_bigport": REJECT,
    "chunk_ext_ctl": REJECT,
    "chunk_ext_empty": REJECT,
    "chunk_size_sp": REJECT,
    # HTTP/1.0 does not require Host; uvicorn closes after a 1.0 response.
    "http10_no_host": ([200], True),
    # RFC 9112 §3.2 allows an empty Host field value.
    "empty_host": OK_OPEN,
    "host_port_ok": OK_OPEN,
    "host_v6_ok": OK_OPEN,
}

# Parsers we do not ship: their full measured tables, with each known gap commented.
DOCUMENTED_TABLES: dict[str, dict[str, Expected]] = {
    "h11": {
        # Gap: bare LF accepted as a line terminator (RFC 9112 §2.2 MAY, but we prefer 400).
        "bare_lf": OK_OPEN,
        # Gap: obs-fold accepted; RFC 9112 §5.2 says reject with 400 or replace with SP.
        "obs_fold": OK_OPEN,
        "two_cl": REJECT,
        # Gap: RFC 9112 §6.3 says a server receiving both Content-Length and Transfer-Encoding
        # MUST close the connection after responding. h11 keeps it open and serves the
        # pipelined request too.
        "cl_te": ([422, 200], False),
        "chunk_ext": ([422], False),
        "no_host": REJECT,
        "space_colon": REJECT,
        "two_host": REJECT,
        "abs_no_host": REJECT,
        "host_path": REJECT,
        "host_at": REJECT,
        "host_space": REJECT,
        "host_badv6": REJECT,
        "host_bigport": REJECT,
        # Gap: RFC 9112 §7.1.1 chunk-ext grammar (token "=" token/quoted-string) is not checked;
        # a control character in the extension value is accepted.
        "chunk_ext_ctl": ([422], False),
        # Gap: §7.1.1 requires a chunk-ext-name after ";"; an empty one is accepted.
        "chunk_ext_empty": ([422], False),
        # Gap: §7.1 chunk-size is 1*HEXDIG with no trailing whitespace; "2 " is accepted.
        "chunk_size_sp": ([422], False),
        "http10_no_host": ([200], True),
        "empty_host": OK_OPEN,
        "host_port_ok": OK_OPEN,
        "host_v6_ok": OK_OPEN,
    },
}

# After a complete response, wait this long for another response or for the server to close.
# uvicorn closes immediately on "connection: close", so a short linger keeps open rows fast.
LINGER = 0.5


def _parse_responses(buffer: bytes) -> tuple[list[tuple[int, bytes]], bytes]:
    """Split complete responses (status line, headers, Content-Length body) off ``buffer``."""
    responses: list[tuple[int, bytes]] = []
    while True:
        end = buffer.find(b"\r\n\r\n")
        if end == -1:
            return responses, buffer
        head = buffer[:end].decode("latin-1").split("\r\n")
        status = int(head[0].split(" ", 2)[1])
        length = 0
        for line in head[1:]:
            name, _, value = line.partition(":")
            if name.strip().lower() == "content-length":
                length = int(value.strip())
        start = end + 4
        if len(buffer) < start + length:
            return responses, buffer
        responses.append((status, buffer[start : start + length]))
        buffer = buffer[start + length :]


def exchange(port: int, data: bytes, timeout: float = 2.0) -> tuple[list[tuple[int, bytes]], bool]:
    """Send ``data`` and collect ``[(status, body), ...]`` plus whether the server closed."""
    responses: list[tuple[int, bytes]] = []
    buffer = b""
    closed = False
    deadline = time.monotonic() + timeout
    with socket.create_connection(("127.0.0.1", port), timeout=timeout) as sock:
        sock.sendall(data)
        while True:
            now = time.monotonic()
            wait = min(deadline - now, LINGER) if responses and not buffer else deadline - now
            if wait <= 0:
                break
            sock.settimeout(wait)
            try:
                chunk = sock.recv(65536)
            except TimeoutError:
                break
            except (ConnectionResetError, ConnectionAbortedError):
                closed = True
                break
            if not chunk:
                closed = True
                break
            buffer += chunk
            parsed, buffer = _parse_responses(buffer)
            responses.extend(parsed)
    return responses, closed


def send_raw(port: int, data: bytes, timeout: float = 2.0) -> tuple[list[int], bool]:
    """Send raw bytes; return the status of every response and whether the server closed."""
    responses, closed = exchange(port, data, timeout)
    return [status for status, _ in responses], closed


@pytest.fixture(scope="module", params=PARSERS)
def wire_server(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> Iterator[tuple[str, int]]:
    parser: str = request.param
    db_path: Path = tmp_path_factory.mktemp(f"wire-{parser}") / "wire.db"
    saved = os.environ.pop("SHORTLINKS_BASE_URL", None)  # read once, inside create_app()
    try:
        app = create_app(db_path=str(db_path))
    finally:
        if saved is not None:
            os.environ["SHORTLINKS_BASE_URL"] = saved
    config = uvicorn.Config(
        app, host="127.0.0.1", port=0, http=parser, log_level="critical", lifespan="on"
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 5
        while not server.started:
            if time.monotonic() > deadline or not thread.is_alive():
                pytest.fail(f"uvicorn ({parser}) did not start within 5 s")
            time.sleep(0.02)
        port = server.servers[0].sockets[0].getsockname()[1]
        yield parser, port
    finally:
        server.should_exit = True
        thread.join(timeout=10)


def expected_table(parser: str) -> dict[str, Expected]:
    """The strict table applies to whichever parser HTTP_PARSER names; others are documented."""
    return SHIPPED_TABLE if parser == HTTP_PARSER else DOCUMENTED_TABLES[parser]


@pytest.mark.parametrize("row", list(VECTORS))
def test_wire(wire_server: tuple[str, int], row: str) -> None:
    parser, port = wire_server
    assert send_raw(port, VECTORS[row]) == expected_table(parser)[row]


def test_tables_cover_every_vector() -> None:
    assert set(SHIPPED_TABLE) == set(VECTORS)
    for parser in PARSERS:
        assert set(expected_table(parser)) == set(VECTORS)


def test_run_command_uses_shipped_parser() -> None:
    project = Path(__file__).resolve().parents[1]
    readme = (project / "README.md").read_text("utf-8")
    assert readme.count(f"uvicorn shortlinks_api.main:app --http {HTTP_PARSER}") >= 2
    # .factory/ is gitignored (factory-local), so it is absent in a CI checkout.
    factory_json = project / ".factory" / "project.json"
    if factory_json.exists():
        commands = json.loads(factory_json.read_text("utf-8"))["commands"]
        assert f"--http {HTTP_PARSER}" in commands["run"]


def test_serves_real_traffic(wire_server: tuple[str, int]) -> None:
    """A valid POST gets 201 over the wire (both parsers, so the shipped one is covered)."""
    _, port = wire_server
    request = (
        b"POST /links HTTP/1.1\r\nHost: a\r\nContent-Type: application/json\r\n"
        b"Content-Length: " + str(len(BODY)).encode() + b"\r\n\r\n" + BODY
    )
    responses, closed = exchange(port, request)
    assert [status for status, _ in responses] == [201]
    assert closed is False
    link = json.loads(responses[0][1])
    assert link["url"] == "https://example.com/x"
    assert link["short_url"].startswith("http://a/")
