"""F6: command line, publisher selection and the polling loop."""

from __future__ import annotations

import argparse
import sqlite3
import sys
import time
from collections.abc import Callable
from datetime import UTC, datetime
from functools import partial

from factory_nudge import config as config_mod
from factory_nudge import db
from factory_nudge.config import Config, ConfigError
from factory_nudge.poll import PollResult, poll
from factory_nudge.publish import MqttPublisher, NtfyPublisher, StdoutPublisher, paho_available
from factory_nudge.rules import parse_ts


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="factory-nudge",
        description="Poll factory.db read-only and send one grouped alert per stuck-build error.",
    )
    p.add_argument("--db", help="path to factory.db (beats FACTORY_DB and [nudge].db)")
    p.add_argument("--state", help="state file (default ~/.factory-nudge/state.json)")
    p.add_argument("--config", help="TOML config (default ./nudge.toml if present)")
    p.add_argument("--once", action="store_true", help="poll once and exit")
    p.add_argument("--dry-run", action="store_true", help="print alerts, send nothing, no state file")
    p.add_argument("--interval", type=float, metavar="MIN", help="minutes between polls (default 5)")
    p.add_argument("--threshold", type=float, metavar="MIN", help="minutes before a build alerts (default 30)")
    p.add_argument("--publisher", choices=config_mod.PUBLISHERS)
    p.add_argument("--now", metavar="ISO", help="override the clock (tests and replay)")
    return p


def make_publisher(cfg: Config, dry_run: bool):
    if cfg.publisher == "mqtt" and not paho_available():
        raise ConfigError('publisher "mqtt" needs paho-mqtt: pip install -e ".[mqtt]"')
    if dry_run:
        return StdoutPublisher()
    if cfg.publisher == "ntfy":
        if not cfg.ntfy_topic:
            raise ConfigError('publisher "ntfy" needs [ntfy].topic in the config')
        return NtfyPublisher(cfg.ntfy_server, cfg.ntfy_topic)
    if not cfg.mqtt.get("host"):
        raise ConfigError('publisher "mqtt" needs [mqtt].host in the config')
    return MqttPublisher(**cfg.mqtt)


def report(result: PollResult) -> None:
    for fp, err in result.failed:
        print(f"factory-nudge: publish failed for {fp}: {err}", file=sys.stderr)


def run_loop(
    poll_fn: Callable[[], object],
    sleep: Callable[[float], object],
    max_polls: int | None = None,
    interval_s: float = 300.0,
) -> None:
    """Poll, sleep interval_s, repeat. A poll error is one stderr line; the loop goes on."""
    n = 0
    while True:
        try:
            poll_fn()
        except Exception as ex:  # keep polling whatever went wrong
            print(f"factory-nudge: poll failed: {type(ex).__name__}: {ex}", file=sys.stderr)
        n += 1
        if max_polls is not None and n >= max_polls:
            return
        sleep(interval_s)


def main(argv: list[str] | None = None, sleep: Callable[[float], object] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        cfg = config_mod.build(args)
        publisher = make_publisher(cfg, args.dry_run)
        fixed_now = parse_ts(args.now) if args.now else None
    except (ConfigError, ValueError) as ex:
        print(f"factory-nudge: config error: {ex}", file=sys.stderr)
        return 2

    settings = cfg.settings()
    state_path = None if args.dry_run else cfg.state

    def once() -> PollResult:
        now = fixed_now or datetime.now(UTC)
        result = poll(partial(db.read, cfg.db), publisher, now, settings, state_path)
        report(result)
        return result

    if args.once:
        try:
            result = once()
        except sqlite3.Error as ex:
            print(f"factory-nudge: cannot read {cfg.db}: {ex}", file=sys.stderr)
            return 1
        except OSError as ex:
            print(f"factory-nudge: poll failed: {ex}", file=sys.stderr)
            return 1
        return 0 if result.ok else 1

    try:
        run_loop(once, sleep or time.sleep, interval_s=cfg.interval_min * 60)
    except KeyboardInterrupt:
        return 0
    return 0
