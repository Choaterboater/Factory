"""Criteria 17-18: ntfy and MQTT wire formats."""

from __future__ import annotations

import json
import threading
import urllib.error
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from factory_nudge.publish import MqttPublisher, NtfyPublisher, StdoutPublisher

BODY = "pr create failed: HTTP 401\nFix: run gh auth login\nKeys: a — b"


class Recorder(BaseHTTPRequestHandler):
    requests: list = []
    status = 200

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        type(self).requests.append(
            {"path": self.path, "body": self.rfile.read(length), "headers": dict(self.headers)}
        )
        self.send_response(type(self).status)
        self.end_headers()
        self.wfile.write(b"{}")

    def log_message(self, *args):
        pass


@pytest.fixture
def server():
    handler = type("H", (Recorder,), {"requests": [], "status": 200})
    srv = HTTPServer(("127.0.0.1", 0), handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        yield srv, handler
    finally:
        srv.shutdown()
        srv.server_close()


def test_ntfy_wire_format(server, monkeypatch):
    srv, handler = server
    monkeypatch.setenv("NUDGE_NTFY_TOKEN", "abc")
    pub = NtfyPublisher(f"http://127.0.0.1:{srv.server_port}/", "factory-topic")
    pub.publish("0933c83dbdab", "18 builds unshipped", BODY, 4, ["warning"])
    assert len(handler.requests) == 1
    req = handler.requests[0]
    assert req["path"] == "/factory-topic"
    assert req["body"] == BODY.encode("utf-8")
    h = req["headers"]
    assert h["Title"] == "18 builds unshipped"
    assert h["Priority"] == "4"
    assert h["Tags"] == "warning"
    assert h["Authorization"] == "Bearer abc"


def test_ntfy_no_token_and_non_ascii_title(server):
    srv, handler = server
    pub = NtfyPublisher(f"http://127.0.0.1:{srv.server_port}", "t")
    pub.publish("fp", "Resolved: café", "x", 2, ["white_check_mark", "x"])
    h = handler.requests[0]["headers"]
    assert "Authorization" not in h
    assert h["Title"] == "Resolved: caf?"
    assert h["Tags"] == "white_check_mark,x"


def test_ntfy_500_raises(server):
    srv, handler = server
    handler.status = 500
    pub = NtfyPublisher(f"http://127.0.0.1:{srv.server_port}", "t")
    with pytest.raises(urllib.error.HTTPError):
        pub.publish("fp", "t", "b", 4, ["warning"])


def test_ntfy_unreachable_raises():
    pub = NtfyPublisher("http://127.0.0.1:9", "t", timeout=2)
    with pytest.raises(OSError):
        pub.publish("fp", "t", "b", 4, ["warning"])


class FakeInfo:
    def __init__(self, rc=0, published=True):
        self.rc, self._published = rc, published

    def wait_for_publish(self, timeout=None):
        pass

    def is_published(self):
        return self._published


class FakeClient:
    def __init__(self, client_id, info=None):
        self.client_id = client_id
        self.calls = []
        self.info = info or FakeInfo()

    def username_pw_set(self, username, password=None):
        self.calls.append(("username_pw_set", username, password))

    def tls_set(self):
        self.calls.append(("tls_set",))

    def connect(self, host, port):
        self.calls.append(("connect", host, port))
        return 0

    def loop_start(self):
        self.calls.append(("loop_start",))

    def loop_stop(self):
        self.calls.append(("loop_stop",))

    def disconnect(self):
        self.calls.append(("disconnect",))

    def publish(self, topic, payload, qos=0, retain=False):
        self.calls.append(("publish", topic, payload, qos, retain))
        return self.info


def test_mqtt_wire_format(monkeypatch):
    monkeypatch.setenv("NUDGE_MQTT_PASSWORD", "s3cret")
    clients = []

    def factory(client_id):
        clients.append(FakeClient(client_id))
        return clients[-1]

    pub = MqttPublisher("broker.local", 1884, username="factory", tls=True, client_factory=factory)
    pub.publish("0933c83dbdab", "18 builds unshipped", BODY, 4, ["warning"])
    (client,) = clients
    assert client.client_id == "factory-nudge"
    payload = json.dumps(
        {"fingerprint": "0933c83dbdab", "title": "18 builds unshipped", "body": BODY, "priority": 4, "tags": ["warning"]},
        sort_keys=True, separators=(",", ":"),
    )
    assert ("publish", "factory/nudge/0933c83dbdab", payload, 1, False) in client.calls
    assert ("username_pw_set", "factory", "s3cret") in client.calls
    assert ("tls_set",) in client.calls
    assert ("connect", "broker.local", 1884) in client.calls
    assert client.calls[-1] == ("disconnect",)


def test_mqtt_unacked_raises():
    pub = MqttPublisher("h", client_factory=lambda cid: FakeClient(cid, FakeInfo(published=False)))
    with pytest.raises(RuntimeError):
        pub.publish("fp", "t", "b", 4, ["warning"])
    pub = MqttPublisher("h", client_factory=lambda cid: FakeClient(cid, FakeInfo(rc=4)))
    with pytest.raises(RuntimeError):
        pub.publish("fp", "t", "b", 4, ["warning"])


def test_mqtt_no_credentials_skips_username():
    clients = []
    pub = MqttPublisher("h", topic_prefix="home/x/", client_factory=lambda cid: clients.append(FakeClient(cid)) or clients[-1])
    pub.publish("fp", "t", "b", 2, ["white_check_mark"])
    names = [c[0] for c in clients[0].calls]
    assert "username_pw_set" not in names and "tls_set" not in names
    assert [c[1] for c in clients[0].calls if c[0] == "publish"] == ["home/x/fp"]


def test_stdout_publisher(capsys):
    StdoutPublisher().publish("fp", "T", "B", 4, ["warning"])
    assert capsys.readouterr().out == "== T [fp] ==\nB\n\n"
