"""Drives an MQTT client (paho or a paho-compatible fake) from Tracker state (SPEC F2-F4)."""

from __future__ import annotations

import json
import logging
import sys
import threading
from collections.abc import Callable
from typing import TextIO

from btbattery.ha import Topics, dumps, state_payload
from btbattery.model import Reading
from btbattery.state import OFFLINE, ONLINE, Tracker

log = logging.getLogger(__name__)

QOS = 1


def make_paho_client(client_id: str):
    """The real client, built the way the CLI builds it."""
    import paho.mqtt.client as mqtt

    return mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id)


def _is_success(reason_code) -> bool:
    failure = getattr(reason_code, "is_failure", None)
    if failure is not None:
        return not failure
    return reason_code == 0


class Publisher:
    """Owns the MQTT session. Thread-safe: paho callbacks arrive on its network thread."""

    def __init__(self, client, topics: Topics, tracker: Tracker):
        self.client = client
        self.topics = topics
        self.tracker = tracker
        self.connected = False
        self.republished = threading.Event()
        self.infos: list = []
        self._lock = threading.RLock()
        self._discovered: dict[str, str] = {}  # addr -> name in the discovery sent this session
        self._availability: dict[str, str] = {}  # addr -> last availability sent this session
        client.on_connect = self._on_connect
        client.on_disconnect = self._on_disconnect
        client.on_message = self._on_message

    # --- session ------------------------------------------------------------------------

    def start(self, host: str, port: int = 1883, *, username: str | None = None,
              password: str | None = None, tls: bool = False, keepalive: int = 60) -> None:
        self.client.will_set(self.topics.status, OFFLINE, qos=QOS, retain=True)
        if username:
            self.client.username_pw_set(username, password)
        if tls:
            self.client.tls_set()
        try:
            self.client.connect(host, port, keepalive=keepalive)
        except OSError as exc:
            # paho's network thread keeps retrying the first connection (e.g. at logon before
            # the network is up); on_connect then republishes everything.
            log.warning("MQTT broker %s:%s not reachable yet (%s); retrying", host, port, exc)
        self.client.loop_start()

    def stop(self, *, publish_offline: bool = True, timeout: float = 10.0) -> None:
        with self._lock:
            if publish_offline and self.connected:
                self._publish(self.topics.status, OFFLINE)
        self.wait_for_publishes(timeout)
        self.client.disconnect()
        self.client.loop_stop()

    def wait_for_publishes(self, timeout: float = 10.0) -> bool:
        ok = True
        for info in list(self.infos):
            try:
                info.wait_for_publish(timeout=timeout)
            except (RuntimeError, ValueError) as exc:
                log.warning("publish not confirmed: %s", exc)
                ok = False
        self.infos.clear()
        return ok

    def _on_connect(self, client, userdata, flags, reason_code, properties=None):
        if not _is_success(reason_code):
            log.error("MQTT connect refused: %s", reason_code)
            return
        log.info("MQTT connected")
        with self._lock:
            self.connected = True
            self._discovered.clear()
            self._availability.clear()
            client.subscribe(self.topics.ha_status, qos=QOS)
            self.republish_all()

    def _on_disconnect(self, client, userdata, flags=None, reason_code=None, properties=None):
        log.warning("MQTT disconnected: %s", reason_code)
        with self._lock:
            self.connected = False
            self._discovered.clear()
            self._availability.clear()

    def _on_message(self, client, userdata, message):
        payload = message.payload
        if isinstance(payload, bytes | bytearray):
            payload = payload.decode("utf-8", "replace")
        if message.topic == self.topics.ha_status and payload.strip() == ONLINE:
            log.info("Home Assistant came online, republishing")
            with self._lock:
                if self.connected:
                    self.republish_all()

    # --- publishing ---------------------------------------------------------------------

    def _publish(self, topic: str, payload: str) -> None:
        info = self.client.publish(topic, payload, qos=QOS, retain=True)
        if info is not None:
            self.infos.append(info)
            if len(self.infos) > 1000:
                del self.infos[:500]

    def _publish_discovery(self, addr: str, name: str) -> None:
        t = self.topics
        self._publish(t.battery_config(addr), dumps(t.battery_config_payload(addr, name)))
        self._publish(t.connected_config(addr), dumps(t.connected_config_payload(addr, name)))
        self._discovered[addr] = name

    def _publish_availability(self, addr: str, value: str) -> None:
        self._publish(self.topics.availability(addr), value)
        self._availability[addr] = value

    def _publish_state(self, addr: str, reading: Reading, at: int) -> None:
        st = self.tracker.devices[addr]
        self._publish(self.topics.state(addr), dumps(state_payload(reading, st.last_seen)))
        self.tracker.mark_published(addr, reading, at)

    def republish_all(self) -> None:
        """Agent online, then all discovery, then all availability, then all state (F4)."""
        with self._lock:
            at = int(self.tracker.now())
            self._publish(self.topics.status, ONLINE)
            known = self.tracker.known()
            for addr in known:
                reading = self.tracker.devices[addr].last_reading
                self._publish_discovery(addr, reading.name)
            for addr in known:
                self._publish_availability(addr, self.tracker.availability(addr, at))
            for addr in known:
                reading = self.tracker.devices[addr].last_reading
                self._publish_state(addr, reading, at)
            self.republished.set()

    def poll(self, readings: list[Reading]) -> None:
        """Record one poll and publish what changed (only while connected)."""
        with self._lock:
            at = self.tracker.observe(readings)
            if not self.connected:
                return
            for addr in self.tracker.known():
                st = self.tracker.devices[addr]
                reading = st.reading
                if reading is not None and self._discovered.get(addr) != reading.name:
                    self._publish_discovery(addr, reading.name)
                avail = self.tracker.availability(addr, at)
                if self._availability.get(addr) != avail:
                    self._publish_availability(addr, avail)
                if reading is not None and self.tracker.state_due(addr, at):
                    self._publish_state(addr, reading, at)


class DryRunClient:
    """A paho-compatible client that prints each publish as one JSON line instead of sending it."""

    def __init__(self, out: TextIO | None = None):
        self.out = out
        self.on_connect = None
        self.on_disconnect = None
        self.on_message = None
        self._connected = False

    def will_set(self, topic, payload=None, qos=0, retain=False, properties=None):
        pass

    def username_pw_set(self, username, password=None):
        pass

    def tls_set(self, ca_certs=None, certfile=None, keyfile=None, cert_reqs=None,
                tls_version=None, ciphers=None, keyfile_password=None, alpn_protocols=None):
        pass

    def connect(self, host, port=1883, keepalive=60, bind_address="", bind_port=0,
                clean_start=3, properties=None):
        self._connected = True
        return 0

    def loop_start(self):
        if self._connected and self.on_connect is not None:
            self.on_connect(self, None, {}, 0, None)
        return 0

    def loop_stop(self):
        return 0

    def disconnect(self, reasoncode=None, properties=None):
        self._connected = False
        return 0

    def subscribe(self, topic, qos=0, options=None, properties=None):
        return (0, 1)

    def publish(self, topic, payload=None, qos=0, retain=False, properties=None):
        out = self.out or sys.stdout
        out.write(json.dumps({"topic": topic, "payload": payload, "retain": retain, "qos": qos})
                  + "\n")
        out.flush()
        return None


def poll_interval(on_battery_power: Callable[[], bool], poll_s: int, poll_s_on_battery: int) -> int:
    try:
        on_battery = on_battery_power()
    except Exception as exc:  # a broken power query must never stop the agent
        log.debug("power status unavailable: %s", exc)
        on_battery = False
    return poll_s_on_battery if on_battery else poll_s


def run_loop(
    publisher: Publisher,
    read: Callable[[], list[Reading]],
    *,
    sleep: Callable[[float], None],
    on_battery_power: Callable[[], bool],
    poll_s: int = 60,
    poll_s_on_battery: int = 300,
    polls: int | None = None,
) -> int:
    """Poll, publish, sleep; forever or for ``polls`` polls. Returns the number of polls."""
    done = 0
    while True:
        try:
            readings = read()
        except Exception as exc:
            log.error("reading battery levels failed: %s", exc)
            readings = None
        if readings is not None:
            publisher.poll(readings)
        done += 1
        if polls is not None and done >= polls:
            return done
        sleep(poll_interval(on_battery_power, poll_s, poll_s_on_battery))
