"""Test doubles. FakeMqttClient only has methods that paho's Client has (drift-guarded in AC15)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Pub:
    topic: str
    payload: object
    qos: int
    retain: bool


class FakeMessageInfo:
    def __init__(self, mid: int):
        self.mid = mid
        self.rc = 0
        self.waited = False

    def wait_for_publish(self, timeout=None):
        self.waited = True

    def is_published(self):
        return True


class FakeMqttClient:
    """Records calls. Publishes made while disconnected are dropped, like a real broker would."""

    def __init__(self):
        self.calls: list[tuple] = []
        self.published: list[Pub] = []
        self.subscriptions: list[str] = []
        self.on_connect = None
        self.on_disconnect = None
        self.on_message = None
        self.is_up = False
        self._mid = 0

    def will_set(self, topic, payload=None, qos=0, retain=False, properties=None):
        self.calls.append(("will_set", topic, payload, qos, retain))

    def username_pw_set(self, username, password=None):
        self.calls.append(("username_pw_set", username, password))

    def tls_set(self, ca_certs=None, certfile=None, keyfile=None):
        self.calls.append(("tls_set",))

    def connect(self, host, port=1883, keepalive=60):
        self.calls.append(("connect", host, port))

    def loop_start(self):
        self.calls.append(("loop_start",))

    def loop_stop(self):
        self.calls.append(("loop_stop",))

    def disconnect(self, reasoncode=None, properties=None):
        self.calls.append(("disconnect",))
        self.is_up = False

    def subscribe(self, topic, qos=0, options=None, properties=None):
        self.subscriptions.append(topic)
        return (0, 1)

    def publish(self, topic, payload=None, qos=0, retain=False, properties=None):
        self._mid += 1
        if self.is_up:
            self.published.append(Pub(topic, payload, qos, retain))
        return FakeMessageInfo(self._mid)


# --- helpers that play the broker's part (module functions, so they are not "client methods") --


def broker_connect(client: FakeMqttClient, rc=0) -> None:
    client.is_up = rc == 0
    client.on_connect(client, None, {}, rc, None)


def broker_drop(client: FakeMqttClient) -> None:
    client.is_up = False
    client.on_disconnect(client, None, {}, 7, None)


@dataclass
class FakeMessage:
    topic: str
    payload: bytes


def broker_send(client: FakeMqttClient, topic: str, payload: str) -> None:
    client.on_message(client, None, FakeMessage(topic, payload.encode()))


class Clock:
    def __init__(self, t: int = 0):
        self.t = t

    def __call__(self) -> int:
        return self.t
