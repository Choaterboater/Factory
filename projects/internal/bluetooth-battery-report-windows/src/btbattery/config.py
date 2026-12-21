"""Configuration: TOML file, then CLI overrides, password only from the environment (SPEC F5)."""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from btbattery.ha import default_node_id, sanitize_node_id

PASSWORD_ENV = "BTBATTERY_MQTT_PASSWORD"


class ConfigError(Exception):
    """Invalid configuration; the CLI exits 2 with this message."""


@dataclass
class MqttConfig:
    host: str | None = None
    port: int = 1883
    username: str | None = None
    password: str | None = None
    client_id: str | None = None
    tls: bool = False


@dataclass
class AgentConfig:
    node_id: str = field(default_factory=default_node_id)
    base_topic: str = "btbattery"
    poll_s: int = 60
    poll_s_on_battery: int = 300
    heartbeat_s: int = 900
    stale_after_s: int = 3600
    discovery_prefix: str = "homeassistant"


@dataclass
class Config:
    mqtt: MqttConfig = field(default_factory=MqttConfig)
    agent: AgentConfig = field(default_factory=AgentConfig)


_MQTT_TYPES = {"host": str, "port": int, "username": str, "client_id": str, "tls": bool}
_AGENT_TYPES = {
    "node_id": str,
    "base_topic": str,
    "poll_s": int,
    "poll_s_on_battery": int,
    "heartbeat_s": int,
    "stale_after_s": int,
    "discovery_prefix": str,
}
_POSITIVE = {"poll_s", "poll_s_on_battery", "heartbeat_s", "stale_after_s", "port"}


def default_config_path() -> Path | None:
    appdata = os.environ.get("APPDATA")
    return Path(appdata) / "btbattery" / "config.toml" if appdata else None


def _check(section: str, key: str, value: object, expected: type) -> object:
    if expected is int and (isinstance(value, bool) or not isinstance(value, int)):
        raise ConfigError(f"[{section}] {key} must be an integer, got {value!r}")
    if not isinstance(value, expected):
        raise ConfigError(f"[{section}] {key} must be a {expected.__name__}, got {value!r}")
    if key in _POSITIVE and value < 1:
        raise ConfigError(f"[{section}] {key} must be an integer >= 1, got {value!r}")
    return value


def _apply(section: str, table: object, types: dict, target: object) -> None:
    if not isinstance(table, dict):
        raise ConfigError(f"[{section}] must be a table")
    for key, value in table.items():
        if key == "password":
            raise ConfigError(
                f"[{section}] password is not allowed in the config file; "
                f"set the environment variable {PASSWORD_ENV} instead"
            )
        if key not in types:
            raise ConfigError(f"unknown config key [{section}] {key}")
        setattr(target, key, _check(section, key, value, types[key]))


def load_config(path: str | Path | None = None, env: dict | None = None) -> Config:
    """Load ``path`` (or the default path if it exists). Raises ConfigError."""
    env = os.environ if env is None else env
    cfg = Config()
    if path is None:
        candidate = default_config_path()
        path = candidate if candidate is not None and candidate.is_file() else None
    if path is not None:
        try:
            data = tomllib.loads(Path(path).read_text(encoding="utf-8"))
        except OSError as exc:
            raise ConfigError(f"cannot read config {path}: {exc}") from exc
        except tomllib.TOMLDecodeError as exc:
            raise ConfigError(f"invalid TOML in {path}: {exc}") from exc
        for section, table in data.items():
            if section == "password":
                raise ConfigError(
                    f"password is not allowed in the config file; set {PASSWORD_ENV} instead"
                )
            if section == "mqtt":
                _apply("mqtt", table, _MQTT_TYPES, cfg.mqtt)
            elif section == "agent":
                _apply("agent", table, _AGENT_TYPES, cfg.agent)
            else:
                raise ConfigError(f"unknown config key {section}")
    cfg.mqtt.password = env.get(PASSWORD_ENV) or None
    cfg.agent.node_id = sanitize_node_id(cfg.agent.node_id)
    if not cfg.agent.node_id:
        raise ConfigError("node_id is empty")
    return cfg


def apply_overrides(cfg: Config, **overrides: object) -> Config:
    """Apply CLI flags that were given (None means not given)."""
    for key in ("host", "port", "username"):
        if overrides.get(key) is not None:
            value = overrides[key]
            if key == "port":
                _check("mqtt", key, value, int)
            setattr(cfg.mqtt, key, value)
    for key in ("node_id", "base_topic", "poll_s"):
        if overrides.get(key) is not None:
            value = overrides[key]
            if key == "poll_s":
                _check("agent", key, value, int)
            setattr(cfg.agent, key, value)
    cfg.agent.node_id = sanitize_node_id(cfg.agent.node_id)
    if not cfg.agent.node_id:
        raise ConfigError("node_id is empty")
    return cfg
