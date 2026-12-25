"""F6: settings from CLI > env > TOML > defaults. Secrets come only from env."""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path

from factory_nudge.db import DEFAULT_DB
from factory_nudge.rules import Settings
from factory_nudge.state import DEFAULT_STATE

DEFAULT_CONFIG = "nudge.toml"
PUBLISHERS = ("ntfy", "mqtt")


class ConfigError(ValueError):
    """Bad configuration: the CLI exits 2 with this message."""


@dataclass
class Config:
    db: str = DEFAULT_DB
    state: str = str(DEFAULT_STATE)
    interval_min: float = 5.0
    threshold_min: float = 30.0
    min_gap_min: float = 60.0
    remind_after_h: float = 24.0
    stale_after_min: float = 15.0
    publisher: str = "ntfy"
    ntfy_server: str = "https://ntfy.sh"
    ntfy_topic: str | None = None
    mqtt: dict = field(default_factory=dict)

    def settings(self) -> Settings:
        return Settings(
            threshold=timedelta(minutes=self.threshold_min),
            stale_after=timedelta(minutes=self.stale_after_min),
            min_gap=timedelta(minutes=self.min_gap_min),
            remind_after=timedelta(hours=self.remind_after_h),
        )


def _number(table: dict, key: str, default: float) -> float:
    value = table.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int | float) or value < 0:
        raise ConfigError(f"[nudge].{key} must be a non-negative number, got {value!r}")
    return float(value)


def _table(data: dict, name: str) -> dict:
    t = data.get(name, {})
    if not isinstance(t, dict):
        raise ConfigError(f"[{name}] must be a table")
    return t


def read_toml(path: str | Path | None) -> dict:
    """Explicit path must exist; default ./nudge.toml is optional."""
    if path is None:
        p = Path(DEFAULT_CONFIG)
        if not p.exists():
            return {}
    else:
        p = Path(path)
        if not p.exists():
            raise ConfigError(f"config file not found: {p}")
    try:
        return tomllib.loads(p.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as ex:
        raise ConfigError(f"cannot read config {p}: {ex}") from ex


def build(args, env: dict | None = None) -> Config:
    """Merge parsed CLI args, environment and TOML into a Config (does not validate publishers)."""
    env = os.environ if env is None else env
    data = read_toml(args.config)
    nudge, ntfy, mqtt = _table(data, "nudge"), _table(data, "ntfy"), _table(data, "mqtt")
    if "password" in mqtt:
        raise ConfigError("[mqtt] password is not allowed in the config file; set NUDGE_MQTT_PASSWORD")
    if "token" in ntfy:
        raise ConfigError("[ntfy] token is not allowed in the config file; set NUDGE_NTFY_TOKEN")

    cfg = Config(
        db=str(nudge.get("db", DEFAULT_DB)),
        state=str(nudge.get("state", DEFAULT_STATE)),
        interval_min=_number(nudge, "interval_min", 5.0),
        threshold_min=_number(nudge, "threshold_min", 30.0),
        min_gap_min=_number(nudge, "min_gap_min", 60.0),
        remind_after_h=_number(nudge, "remind_after_h", 24.0),
        stale_after_min=_number(nudge, "stale_after_min", 15.0),
        publisher=str(nudge.get("publisher", "ntfy")),
        ntfy_server=str(ntfy.get("server", "https://ntfy.sh")),
        ntfy_topic=ntfy.get("topic") or None,
        mqtt={
            "host": mqtt.get("host"),
            "port": int(mqtt.get("port", 1883)),
            "username": mqtt.get("username"),
            "client_id": str(mqtt.get("client_id", "factory-nudge")),
            "tls": bool(mqtt.get("tls", False)),
            "topic_prefix": str(mqtt.get("topic_prefix", "factory/nudge")),
        },
    )
    if env.get("FACTORY_DB"):
        cfg.db = env["FACTORY_DB"]
    if args.db:
        cfg.db = args.db
    if args.state:
        cfg.state = args.state
    if args.interval is not None:
        cfg.interval_min = args.interval
    if args.threshold is not None:
        cfg.threshold_min = args.threshold
    if args.publisher:
        cfg.publisher = args.publisher
    if cfg.publisher not in PUBLISHERS:
        raise ConfigError(f"publisher must be one of {', '.join(PUBLISHERS)}, got {cfg.publisher!r}")
    return cfg
