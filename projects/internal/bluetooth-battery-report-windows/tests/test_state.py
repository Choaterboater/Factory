"""AC11 (freshness) and AC12 (heartbeat) with an injected clock."""

import json

from btbattery.ha import Topics
from btbattery.model import Reading
from btbattery.publisher import Publisher
from btbattery.state import OFFLINE, ONLINE, Tracker
from fakes import Clock, FakeMqttClient, broker_connect

A = "d0491656cd69"


def r(battery=50, connected=False, source="pnp", name="MX Master 3S"):
    return Reading(A, name, battery, source, connected)


# --- AC11 -----------------------------------------------------------------------------------


def test_ac11_stale_boundary():
    clock = Clock(1000)
    t = Tracker(clock, stale_after_s=3600)
    t.observe([r(connected=True)])
    assert t.devices[A].last_seen == 1000
    clock.t = 4600
    t.observe([r(connected=False)])
    assert t.availability(A) == ONLINE
    clock.t = 4601
    t.observe([r(connected=False)])
    assert t.availability(A) == OFFLINE


def test_ac11_first_poll_disconnected_is_offline():
    t = Tracker(Clock(0))
    t.observe([r(connected=False)])
    assert t.devices[A].last_seen is None
    assert t.availability(A) == OFFLINE


def test_ac11_value_change_while_disconnected_sets_last_seen():
    clock = Clock(10)
    t = Tracker(clock)
    t.observe([r(battery=50)])
    clock.t = 70
    t.observe([r(battery=49)])
    assert t.devices[A].last_seen == 70
    assert t.availability(A) == ONLINE
    clock.t = 130
    t.observe([r(battery=49)])
    assert t.devices[A].last_seen == 70


def test_ac11_disappearing_device_published_offline():
    clock = Clock(0)
    client = FakeMqttClient()
    pub = Publisher(client, Topics("pc"), Tracker(clock))
    broker_connect(client)
    pub.poll([r(connected=True)])
    avail = [p for p in client.published if p.topic.endswith(f"{A}/availability")]
    assert avail[-1].payload == ONLINE
    clock.t = 60
    pub.poll([])
    avail = [p for p in client.published if p.topic.endswith(f"{A}/availability")]
    assert avail[-1].payload == OFFLINE and avail[-1].retain


def test_availability_published_only_on_change():
    clock = Clock(0)
    client = FakeMqttClient()
    pub = Publisher(client, Topics("pc"), Tracker(clock))
    broker_connect(client)
    for t in (0, 60, 120):
        clock.t = t
        pub.poll([r(connected=True)])
    avail = [p for p in client.published if p.topic.endswith("/availability")]
    assert [p.payload for p in avail] == [ONLINE]


# --- AC12 -----------------------------------------------------------------------------------


def _states(client):
    return [p for p in client.published if p.topic.endswith("/state")]


def test_ac12_heartbeat_boundary():
    clock = Clock(0)
    client = FakeMqttClient()
    pub = Publisher(client, Topics("pc"), Tracker(clock, heartbeat_s=900))
    broker_connect(client)
    pub.poll([r()])
    assert len(_states(client)) == 1
    clock.t = 899
    pub.poll([r()])
    assert len(_states(client)) == 1
    clock.t = 900
    pub.poll([r()])
    assert len(_states(client)) == 2


def test_ac12_any_change_publishes_immediately():
    for changed in (r(battery=49), r(connected=True), r(source="pnp_alt"), r(name="Renamed")):
        clock = Clock(0)
        client = FakeMqttClient()
        pub = Publisher(client, Topics("pc"), Tracker(clock))
        broker_connect(client)
        pub.poll([r()])
        clock.t = 1
        pub.poll([changed])
        states = _states(client)
        assert len(states) == 2, changed
        body = json.loads(states[-1].payload)
        assert (body["battery"], body["connected"], body["source"], body["name"]) == (
            changed.battery, changed.connected, changed.source, changed.name)


def test_tracker_state_due_pure():
    clock = Clock(0)
    t = Tracker(clock, heartbeat_s=900)
    t.observe([r()])
    assert t.state_due(A)
    t.mark_published(A, r())
    clock.t = 899
    assert not t.state_due(A)
    clock.t = 900
    assert t.state_due(A)
