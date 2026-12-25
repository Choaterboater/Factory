"""F5: publishers. Each has publish(fingerprint, title, body, priority, tags) and raises on failure."""

from __future__ import annotations

import json
import os
import sys
import urllib.request
from collections.abc import Callable
from typing import Any, Protocol, TextIO

NTFY_TOKEN_ENV = "NUDGE_NTFY_TOKEN"
MQTT_PASSWORD_ENV = "NUDGE_MQTT_PASSWORD"


class Publisher(Protocol):
    def publish(self, fingerprint: str, title: str, body: str, priority: int, tags: list[str]) -> None: ...


class PublishError(RuntimeError):
    pass


class StdoutPublisher:
    """--dry-run: print what would be sent."""

    def __init__(self, out: TextIO | None = None):
        self.out = out

    def publish(self, fingerprint, title, body, priority, tags) -> None:
        out = self.out or sys.stdout
        out.write(f"== {title} [{fingerprint}] ==\n{body}\n\n")
        out.flush()


class NtfyPublisher:
    def __init__(self, server: str, topic: str, timeout: float = 10.0):
        self.url = f"{server.rstrip('/')}/{topic}"
        self.timeout = timeout

    def publish(self, fingerprint, title, body, priority, tags) -> None:
        headers = {
            "Title": title.encode("ascii", errors="replace").decode("ascii"),
            "Priority": str(priority),
            "Tags": ",".join(tags),
        }
        token = os.environ.get(NTFY_TOKEN_ENV)
        if token:
            headers["Authorization"] = f"Bearer {token}"
        req = urllib.request.Request(self.url, data=body.encode("utf-8"), headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:  # HTTPError/URLError raise
            if not 200 <= resp.status < 300:
                raise PublishError(f"ntfy answered HTTP {resp.status}")


def _paho_client(client_id: str) -> Any:
    import paho.mqtt.client as mqtt  # lazy: only the MQTT path needs paho

    return mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id)


def paho_available() -> bool:
    try:
        import paho.mqtt.client  # noqa: F401
    except ImportError:
        return False
    return True


class MqttPublisher:
    def __init__(
        self,
        host: str,
        port: int = 1883,
        username: str | None = None,
        client_id: str = "factory-nudge",
        tls: bool = False,
        topic_prefix: str = "factory/nudge",
        client_factory: Callable[[str], Any] | None = None,
        timeout: float = 10.0,
    ):
        self.host, self.port, self.username = host, int(port), username
        self.client_id, self.tls = client_id, bool(tls)
        self.topic_prefix = topic_prefix.rstrip("/")
        self.client_factory = client_factory or _paho_client
        self.timeout = timeout

    @staticmethod
    def payload(fingerprint, title, body, priority, tags) -> str:
        data = {"fingerprint": fingerprint, "title": title, "body": body, "priority": priority, "tags": tags}
        return json.dumps(data, sort_keys=True, separators=(",", ":"))

    def publish(self, fingerprint, title, body, priority, tags) -> None:
        client = self.client_factory(self.client_id)
        password = os.environ.get(MQTT_PASSWORD_ENV)
        if self.username or password:
            client.username_pw_set(self.username, password)
        if self.tls:
            client.tls_set()
        rc = client.connect(self.host, self.port)
        if rc not in (0, None):
            raise PublishError(f"MQTT connect failed: rc={rc}")
        client.loop_start()
        try:
            info = client.publish(
                f"{self.topic_prefix}/{fingerprint}",
                self.payload(fingerprint, title, body, priority, tags),
                qos=1,
                retain=False,
            )
            if getattr(info, "rc", 0) != 0:
                raise PublishError(f"MQTT publish failed: rc={info.rc}")
            info.wait_for_publish(timeout=self.timeout)
            if not info.is_published():
                raise PublishError("MQTT publish not acknowledged in time")
        finally:
            client.loop_stop()
            client.disconnect()
