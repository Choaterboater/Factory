"""AC16: model-based test of Tracker + Publisher with Hypothesis.

Actions: polls with a randomly changed device set, the clock advancing (as the run loop does, one
poll at most every POLL_S), broker outages with reconnect, and HA birth messages. A shadow model
written from the spec (not from Tracker) decides what availability must be.
"""

from __future__ import annotations

import json

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule

from btbattery.ha import Topics
from btbattery.model import Reading
from btbattery.publisher import Publisher
from btbattery.state import Tracker
from fakes import Clock, FakeMqttClient, broker_connect, broker_drop, broker_send

ADDRS = ["d0491656cd69", "e99a984fde0b", "f46ad7328a72", "a4c138b79fa0"]
# Names have spaces and capitals, so they can't collide with lowercase topic segments.
NAMES = ["MX Master 3S", "MX Keys Mac", "Xbox Wireless Controller", "Pad Two", "Ünïcode Mouse"]
STALE, HEARTBEAT, POLL_S = 3600, 900, 60
STATE_KEYS = {"battery", "connected", "source", "name", "last_seen"}

T = Topics("modelpc")


class RecordingClient(FakeMqttClient):
    """Adds the delivery time and the connection epoch to each delivered publish."""

    def __init__(self, clock):
        super().__init__()
        self.clock = clock
        self.epoch = 0
        self.log: list[tuple[int, int, str, object]] = []  # (epoch, time, topic, payload)

    def publish(self, topic, payload=None, qos=0, retain=False, properties=None):
        info = super().publish(topic, payload, qos, retain, properties)
        if self.is_up:
            assert retain is True and qos == 1
            self.log.append((self.epoch, self.clock.t, topic, payload))
        return info


def _addr_of(topic: str) -> str | None:
    for a in ADDRS:
        if a in topic:
            return a
    return None


change = st.sampled_from(["keep", "vanish", "value", "connect", "disconnect", "rename", "appear"])


class AgentMachine(RuleBasedStateMachine):
    def __init__(self):
        super().__init__()
        self.clock = Clock(1_000_000)
        self.client = RecordingClient(self.clock)
        self.pub = Publisher(self.client, T, Tracker(self.clock, stale_after_s=STALE,
                                                     heartbeat_s=HEARTBEAT))
        self.world: dict[str, Reading] = {}
        # shadow model, from the spec
        self.present: set[str] = set()
        self.last_value: dict[str, int] = {}
        self.last_seen: dict[str, int] = {}
        self.checked = 0
        self._connect()

    # --- helpers ------------------------------------------------------------------------

    def _connect(self):
        self.client.epoch += 1
        broker_connect(self.client)

    def _poll(self):
        readings = sorted(self.world.values(), key=lambda r: r.address)
        now = self.clock.t
        for r in readings:
            prev = self.last_value.get(r.address)
            if r.connected or (prev is not None and prev != r.battery):
                self.last_seen[r.address] = now
            self.last_value[r.address] = r.battery
        self.present = {r.address for r in readings}
        self.pub.poll(readings)

    def _advance(self, seconds: int):
        """Time passes inside the run loop: a poll every POLL_S (and one at the end)."""
        remaining = seconds
        while remaining > 0:
            step = min(POLL_S, remaining)
            self.clock.t += step
            remaining -= step
            self._poll()

    def _expected_availability(self, addr: str) -> str:
        seen = self.last_seen.get(addr)
        ok = addr in self.present and seen is not None and self.clock.t - seen <= STALE
        return "online" if ok else "offline"

    # --- rules --------------------------------------------------------------------------

    @rule(changes=st.lists(st.tuples(st.sampled_from(ADDRS), change,
                                     st.integers(0, 100), st.sampled_from(NAMES)),
                           max_size=4))
    def poll(self, changes):
        for addr, what, value, name in changes:
            cur = self.world.get(addr)
            if what == "vanish":
                self.world.pop(addr, None)
            elif what == "appear" or cur is None:
                if what != "keep":
                    self.world[addr] = Reading(addr, name, value, "pnp", what == "connect")
            elif what == "value":
                self.world[addr] = Reading(addr, cur.name, value, cur.source, cur.connected)
            elif what in ("connect", "disconnect"):
                self.world[addr] = Reading(addr, cur.name, cur.battery, cur.source,
                                           what == "connect")
            elif what == "rename":
                self.world[addr] = Reading(addr, name, cur.battery, cur.source, cur.connected)
        self._poll()

    @rule(seconds=st.integers(0, 5000))
    def advance_clock(self, seconds):
        self._advance(seconds)

    @rule(outage=st.integers(0, 3000))
    def broker_reconnect(self, outage):
        broker_drop(self.client)
        self._advance(outage)
        self._connect()

    @rule()
    def ha_birth(self):
        broker_send(self.client, T.ha_status, "online")

    @rule()
    def ha_offline_message(self):
        n = len(self.client.log)
        broker_send(self.client, T.ha_status, "offline")
        assert len(self.client.log) == n

    # --- invariants ---------------------------------------------------------------------

    @invariant()
    def a_state_only_after_discovery_in_same_session(self):
        configs: dict[int, set[tuple[str, str]]] = {}
        for epoch, _, topic, _ in self.client.log:
            addr = _addr_of(topic)
            if topic.endswith("/config"):
                configs.setdefault(epoch, set()).add((addr, topic.split("/")[1]))
            elif topic.endswith("/state"):
                have = configs.get(epoch, set())
                assert (addr, "sensor") in have and (addr, "binary_sensor") in have, topic

    @invariant()
    def b_availability_matches_rule(self):
        latest: dict[str, str] = {}
        for epoch, _, topic, payload in self.client.log:
            if epoch == self.client.epoch and topic.endswith("/availability"):
                latest[_addr_of(topic)] = payload
        for addr in set(self.last_value):  # every device ever seen
            assert latest.get(addr) == self._expected_availability(addr), (
                addr, latest.get(addr), self.last_seen.get(addr), self.clock.t)

    @invariant()
    def c_heartbeat_while_connected(self):
        last_state: dict[str, int] = {}
        for epoch, t, topic, _ in self.client.log:
            if epoch == self.client.epoch and topic.endswith("/state"):
                last_state[_addr_of(topic)] = t
        for addr in self.present:
            assert addr in last_state, addr
            assert self.clock.t - last_state[addr] <= HEARTBEAT + POLL_S, addr

    @invariant()
    def d_state_payloads_are_json_with_keys(self):
        for _, _, topic, payload in self.client.log[self.checked:]:
            if topic.endswith("/state"):
                body = json.loads(payload)
                assert set(body) == STATE_KEYS
                assert isinstance(body["battery"], int) and 0 <= body["battery"] <= 100
            if topic.endswith("/config"):
                json.loads(payload)

    @invariant()
    def e_no_friendly_name_in_topics(self):
        for _, _, topic, _ in self.client.log[self.checked:]:
            for name in NAMES:
                assert name not in topic and name.lower() not in topic
        self.checked = len(self.client.log)


AgentMachine.TestCase.settings = settings(max_examples=200, stateful_step_count=30,
                                          deadline=None)
test_ac16_model_based = AgentMachine.TestCase
