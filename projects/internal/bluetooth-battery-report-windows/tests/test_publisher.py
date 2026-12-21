"""AC14 (publisher with a fake client) and AC15 (mock-drift guard)."""

import inspect
import io
import json

import paho.mqtt.client as paho

from btbattery.ha import Topics
from btbattery.model import Reading
from btbattery.publisher import DryRunClient, Publisher, make_paho_client
from btbattery.state import Tracker
from fakes import Clock, FakeMqttClient, broker_connect, broker_drop, broker_send

DEVS = [
    Reading("d0491656cd69", "MX Master 3S", 50, "pnp", True),
    Reading("f46ad7328a72", "Xbox Wireless Controller", 100, "pnp", False),
]
T = Topics("pc")


def kind(topic: str) -> str:
    if topic == T.status:
        return "status"
    if topic.endswith("/config"):
        return "config"
    return topic.rsplit("/", 1)[-1]


def make():
    clock = Clock(1000)
    client = FakeMqttClient()
    pub = Publisher(client, T, Tracker(clock))
    return clock, client, pub


# --- AC14 -----------------------------------------------------------------------------------


def test_ac14_will_set_before_connect():
    _, client, pub = make()
    pub.start("broker", 1883, username="u", password="p")
    names = [c[0] for c in client.calls]
    assert names.index("will_set") < names.index("connect")
    assert client.calls[names.index("will_set")] == (
        "will_set", "btbattery/pc/status", "offline", 1, True)
    assert ("username_pw_set", "u", "p") in client.calls
    assert names[-1] == "loop_start"


def test_ac14_on_connect_republish_order_and_subscribe():
    _, client, pub = make()
    pub.poll(DEVS)  # before the connection: nothing sent
    assert client.published == []
    broker_connect(client)
    assert client.subscriptions == ["homeassistant/status"]
    kinds = [kind(p.topic) for p in client.published]
    assert kinds == ["status", "config", "config", "config", "config",
                     "availability", "availability", "state", "state"]
    assert client.published[0].payload == "online"
    assert all(p.retain and p.qos == 1 for p in client.published)


def test_ac14_reconnect_republishes_again():
    clock, client, pub = make()
    broker_connect(client)
    pub.poll(DEVS)
    broker_drop(client)
    clock.t += 30
    pub.poll(DEVS)  # disconnected: not published
    n = len(client.published)
    broker_connect(client)
    kinds = [kind(p.topic) for p in client.published[n:]]
    assert kinds[0] == "status" and kinds.count("config") == 4 and kinds[-2:] == ["state", "state"]


def test_ac14_ha_birth_republishes_discovery():
    _, client, pub = make()
    broker_connect(client)
    pub.poll(DEVS)
    n = len(client.published)
    broker_send(client, "homeassistant/status", "online")
    again = client.published[n:]
    assert [kind(p.topic) for p in again].count("config") == 4
    assert kind(again[0].topic) == "status"
    assert all(p.retain for p in again)


def test_ac14_other_ha_status_republishes_nothing():
    _, client, pub = make()
    broker_connect(client)
    pub.poll(DEVS)
    n = len(client.published)
    broker_send(client, "homeassistant/status", "offline")
    broker_send(client, "some/other/topic", "online")
    assert client.published[n:] == []


def test_unreachable_broker_still_starts_loop():
    _, client, pub = make()

    def refuse(host, port=1883, keepalive=60):
        raise ConnectionRefusedError("refused")

    client.connect = refuse
    pub.start("nowhere", 1883)
    assert client.calls[-1] == ("loop_start",)
    broker_connect(client)  # the retry succeeds later
    assert client.published[0].payload == "online"


def test_ac14_failed_connect_publishes_nothing():
    _, client, pub = make()
    client.on_connect(client, None, {}, 5, None)
    assert client.published == [] and not pub.connected


def test_stop_publishes_offline_and_waits():
    _, client, pub = make()
    broker_connect(client)
    pub.poll(DEVS)
    pub.stop(publish_offline=True)
    assert client.published[-1].topic == T.status and client.published[-1].payload == "offline"
    names = [c[0] for c in client.calls]
    assert names[-2:] == ["disconnect", "loop_stop"]


def test_stop_once_does_not_publish_offline():
    _, client, pub = make()
    broker_connect(client)
    pub.poll(DEVS)
    pub.stop(publish_offline=False)
    assert all(p.payload != "offline" for p in client.published if p.topic == T.status)


def test_dry_run_client_prints_json_lines():
    out = io.StringIO()
    pub = Publisher(DryRunClient(out), T, Tracker(Clock(0)))
    pub.poll(DEVS)
    pub.start("dry-run")
    lines = [json.loads(line) for line in out.getvalue().splitlines()]
    assert lines[0] == {"topic": "btbattery/pc/status", "payload": "online", "retain": True, "qos": 1}
    assert len(lines) == 1 + 4 + 2 + 2


# --- AC15: mock-drift guard -----------------------------------------------------------------


def _public_methods(cls):
    return {n for n, v in vars(cls).items() if callable(v) and not n.startswith("_")}


def test_ac15_fake_methods_exist_on_paho():
    for cls in (FakeMqttClient, DryRunClient):
        missing = {m for m in _public_methods(cls) if not hasattr(paho.Client, m)}
        assert not missing, f"{cls.__name__} has methods paho lacks: {missing}"


def test_ac15_parameter_names_subset_of_paho():
    for cls in (FakeMqttClient, DryRunClient):
        for name in ("publish", "will_set", "subscribe", "connect", "username_pw_set",
                     "disconnect", "tls_set"):
            ours = set(inspect.signature(getattr(cls, name)).parameters) - {"self"}
            theirs = set(inspect.signature(getattr(paho.Client, name)).parameters) - {"self"}
            assert ours <= theirs, f"{cls.__name__}.{name}: {ours - theirs}"


def test_ac15_callback_attributes_exist_on_paho():
    c = make_paho_client("btbattery-test")
    for attr in ("on_connect", "on_disconnect", "on_message"):
        assert hasattr(c, attr)


def test_ac15_real_client_from_cli_factory():
    c = make_paho_client("btbattery-test")
    assert isinstance(c, paho.Client)
    assert c.protocol == paho.MQTTv311
    # VERSION2 callbacks: Publisher can attach to the real client without connecting.
    pub = Publisher(c, T, Tracker(Clock(0)))
    assert c.on_connect == pub._on_connect
