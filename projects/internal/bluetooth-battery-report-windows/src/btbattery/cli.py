"""Command line: `btbattery list | publish | run`."""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from collections.abc import Callable

from btbattery import __version__
from btbattery.config import ConfigError, apply_overrides, load_config
from btbattery.ha import Topics
from btbattery.model import Reading
from btbattery.publisher import DryRunClient, Publisher, make_paho_client, run_loop
from btbattery.reader_fake import FakeReader, FakeReaderError
from btbattery.state import Tracker

log = logging.getLogger("btbattery")

CONNECT_TIMEOUT_S = 10.0


def _reader(args) -> Callable[[], list[Reading]]:
    if args.fake_devices:
        return FakeReader.from_file(args.fake_devices).read
    from btbattery.reader_winrt import WinRTReader

    return WinRTReader().read


def _common(p: argparse.ArgumentParser) -> None:
    p.add_argument("--fake-devices", metavar="PATH",
                   help="read devices from a JSON file (same shape as `list --json`) instead of Windows")
    p.add_argument("--config", metavar="PATH",
                   help=r"TOML config file (default: %%APPDATA%%\btbattery\config.toml if it exists)")
    p.add_argument("-v", "--verbose", action="store_true", help="debug logging on stderr")


def _mqtt_opts(p: argparse.ArgumentParser) -> None:
    p.add_argument("--host", help="MQTT broker host (required unless --dry-run)")
    p.add_argument("--port", type=int, help="MQTT broker port (default 1883)")
    p.add_argument("--username", help="MQTT username; the password comes from BTBATTERY_MQTT_PASSWORD")
    p.add_argument("--node-id", help="node id in topics (default: hostname, sanitised)")
    p.add_argument("--base-topic", help="base topic (default btbattery)")
    p.add_argument("--dry-run", action="store_true",
                   help="print each publish as a JSON line instead of connecting")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="btbattery",
        description="Publish the Bluetooth battery levels Windows knows to MQTT (Home Assistant discovery).",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", metavar="{list,publish,run}")

    p_list = sub.add_parser("list", help="print the battery levels Windows has stored")
    _common(p_list)
    p_list.add_argument("--json", action="store_true", help="print a JSON array")

    p_pub = sub.add_parser("publish", help="read once, publish everything, disconnect")
    _common(p_pub)
    _mqtt_opts(p_pub)
    p_pub.add_argument("--once", action="store_true",
                       help="accepted for clarity; publish always runs a single poll")

    p_run = sub.add_parser("run", help="poll and publish until stopped (Ctrl+C)")
    _common(p_run)
    _mqtt_opts(p_run)
    p_run.add_argument("--once", action="store_true", help="one poll, then disconnect (like publish)")
    p_run.add_argument("--polls", type=int, metavar="N", help="stop after N polls")
    p_run.add_argument("--poll-s", type=int, metavar="S", help="poll interval on AC power (default 60)")
    return parser


def _print_table(readings: list[Reading]) -> None:
    rows = [("ADDRESS", "NAME", "BATTERY", "SOURCE", "CONNECTED")]
    rows += [(r.address, r.name, f"{r.battery}%", r.source, "yes" if r.connected else "no")
             for r in readings]
    widths = [max(len(row[i]) for row in rows) for i in range(5)]
    for row in rows:
        print("  ".join(cell.ljust(w) for cell, w in zip(row, widths, strict=True)).rstrip())
    if not readings:
        print("(no paired Bluetooth device reports a battery level)")


def _cmd_list(args) -> int:
    readings = sorted(_reader(args)(), key=lambda r: r.address)
    if args.json:
        print(json.dumps([r.to_dict() for r in readings]))
    else:
        _print_table(readings)
    return 0


def _cmd_publish(args, *, once: bool) -> int:
    cfg = load_config(args.config)
    apply_overrides(cfg, host=args.host, port=args.port, username=args.username,
                    node_id=args.node_id, base_topic=args.base_topic,
                    poll_s=getattr(args, "poll_s", None))
    if args.polls is not None and args.polls < 1:
        raise ConfigError("--polls must be >= 1")
    if not args.dry_run and not cfg.mqtt.host:
        raise ConfigError("--host is required (or set [mqtt] host in the config file)")
    read = _reader(args)

    a = cfg.agent
    topics = Topics(a.node_id, a.base_topic, a.discovery_prefix)
    tracker = Tracker(lambda: int(time.time()), stale_after_s=a.stale_after_s,
                      heartbeat_s=a.heartbeat_s)
    client = DryRunClient() if args.dry_run else make_paho_client(
        cfg.mqtt.client_id or f"btbattery-{a.node_id}")
    pub = Publisher(client, topics, tracker)

    if once:
        pub.poll(read())  # not connected yet: records state; on_connect publishes it in order
    pub.start(cfg.mqtt.host or "dry-run", cfg.mqtt.port, username=cfg.mqtt.username,
              password=cfg.mqtt.password, tls=cfg.mqtt.tls)
    if once:
        if not pub.republished.wait(CONNECT_TIMEOUT_S):
            log.error("could not connect to MQTT broker %s:%s", cfg.mqtt.host, cfg.mqtt.port)
            pub.stop(publish_offline=False, timeout=1)
            return 1
        ok = pub.wait_for_publishes(10.0)
        pub.stop(publish_offline=False)
        return 0 if ok else 1

    from btbattery.power import on_battery_power

    try:
        run_loop(pub, read, sleep=time.sleep, on_battery_power=on_battery_power,
                 poll_s=a.poll_s, poll_s_on_battery=a.poll_s_on_battery, polls=args.polls)
    except KeyboardInterrupt:
        log.info("stopping")
    pub.stop(publish_offline=True)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    # A piped/redirected stdout on Windows uses the ANSI code page (cp1252); a device name outside
    # it must not crash the table. JSON output is already ASCII-escaped.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    if args.command is None:
        parser.print_help()
        return 0
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s", stream=sys.stderr)
    try:
        if args.command == "list":
            return _cmd_list(args)
        if args.command == "publish":
            args.polls = None
            return _cmd_publish(args, once=True)
        return _cmd_publish(args, once=args.once)
    except (ConfigError, FakeReaderError) as exc:
        print(f"btbattery: error: {exc}", file=sys.stderr)
        return 2
    except ImportError as exc:
        print(f"btbattery: error: Windows Bluetooth support unavailable ({exc}); "
              "this reader needs Windows and the winrt packages", file=sys.stderr)
        return 1
