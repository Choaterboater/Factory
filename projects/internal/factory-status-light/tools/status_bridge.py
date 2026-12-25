"""Factory status light bridge: polls the factory dashboard and writes one status line per poll to the
board's serial port.

Line format (see SPEC.md "The line protocol"):

    S running=<0|1> paused=<0|1> failed=<0|1> daemon=<0|1> blocked=<0|1> count=<0..99>\\n

count is how many builds wait on you: `unshipped` + `failed_builds` from /api/status, capped at 99.
blocked=1 means "finished, but waiting on you": the dashboard's stored GitHub login check failed
(`github.ok` is exactly false) or count > 0.

The board answers a BOOT-button acknowledge with a bare "ACK count=<n>" line; the bridge reads those
without blocking once per poll and logs them.

Usage:
    python tools/status_bridge.py --port COM5
    python tools/status_bridge.py --once --dry-run

Only the standard library is imported at start-up; `serial` (pyserial) is imported the first time a
real port is opened, so `--help` and `--dry-run` work without it.
"""
from __future__ import annotations

import argparse
import http.client
import json
import os
import re
import sys
import time
import urllib.request
from datetime import datetime, timezone
from typing import Any, Callable, Optional

DEFAULT_URL = "http://127.0.0.1:8765/api/status"
DEFAULT_INTERVAL = 2.0
FETCH_TIMEOUT_S = 1.5
HEARTBEAT_MAX_AGE_S = 120.0
BAUDRATE = 115200
BACKOFF_S = (2, 4, 8, 16, 30)  # then 30 for ever
COUNT_MAX = 99
ACK_RE = re.compile(rb"ACK count=(0|[1-9][0-9]?)")
RX_LINE_MAX = 256  # a partial line from the board longer than this is thrown away

# Errors a fetch may raise that mean "no usable status this poll". URLError, timeouts and connection
# errors are OSError; bad JSON and bad bytes are ValueError; truncated responses are HTTPException.
FETCH_ERRORS = (OSError, ValueError, http.client.HTTPException)
# pyserial's SerialException (and SerialTimeoutException) subclass IOError == OSError.
SERIAL_ERRORS = (OSError,)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def fetch_status(url: str, timeout: float = FETCH_TIMEOUT_S) -> Any:
    """GET the dashboard's /api/status and return the decoded JSON. Raises on any failure."""
    with urllib.request.urlopen(url, timeout=timeout) as resp:  # non-2xx raises HTTPError
        if resp.status != 200:
            raise ValueError(f"HTTP {resp.status}")
        return json.loads(resp.read().decode("utf-8"))


def _is_positive_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0


def _parse_heartbeat(value: Any) -> Optional[datetime]:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if text.endswith(("Z", "z")):  # fromisoformat accepts "Z" only from Python 3.11
        text = text[:-1] + "+00:00"
    try:
        stamp = datetime.fromisoformat(text)
    except ValueError:
        return None
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return stamp


def _count_field(value: Any) -> int:
    """A build count from /api/status: an int (not a bool) above 0, else 0."""
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 0


def github_signed_out(github: Any) -> bool:
    """True only for {"ok": false}. A missing check, null, or any other value is not treated as signed out,
    as the daemon does (`was.get("ok", True)`), so a fresh install does not start out blocked."""
    return isinstance(github, dict) and github.get("ok") is False


def build_line(status: Any, now: datetime) -> Optional[str]:
    """Turn an /api/status response into a protocol line (with "\\n"), or None if it is not a JSON object."""
    if not isinstance(status, dict):
        return None

    board = status.get("board")
    board = board if isinstance(board, dict) else {}
    agents = status.get("agents")
    agents = agents if isinstance(agents, list) else []
    running = _is_positive_number(board.get("running")) or any(
        isinstance(a, dict) and a.get("status") == "running" for a in agents)

    paused = bool(status.get("paused"))

    # Only the last finished task decides "failed"; board["failed"] counts every failed task in the
    # recent list and would keep the light red for ever (SPEC [R2]).
    last = status.get("last_finished")
    failed = isinstance(last, dict) and last.get("status") == "failed"

    stamp = _parse_heartbeat(status.get("heartbeat"))
    daemon = stamp is not None and (now - stamp).total_seconds() <= HEARTBEAT_MAX_AGE_S

    count = min(COUNT_MAX, _count_field(status.get("unshipped")) + _count_field(status.get("failed_builds")))
    blocked = github_signed_out(status.get("github")) or count > 0

    return (f"S running={int(running)} paused={int(paused)} failed={int(failed)} daemon={int(daemon)}"
            f" blocked={int(blocked)} count={count}\n")


def poll_once(fetch: Callable[[], Any], now: Callable[[], datetime]) -> Optional[str]:
    """One poll: fetch and build the line. Returns None (send nothing) if the fetch fails."""
    try:
        status = fetch()
    except FETCH_ERRORS as exc:
        log(f"dashboard: {exc}")
        return None
    return build_line(status, now())


def log(msg: str) -> None:
    print(f"status_bridge: {msg}", file=sys.stderr, flush=True)


def default_serial_factory():
    import serial  # pyserial; imported here so --help and --dry-run work without it
    return serial.Serial()


class SerialLink:
    """Keeps one serial port open across polls and tracks the reconnect backoff."""

    def __init__(self, port: str, serial_factory: Callable[[], Any] = default_serial_factory):
        self.port = port
        self.serial_factory = serial_factory
        self.ser = None
        self.failures = 0
        self._rx = bytearray()   # bytes from the board after the last newline
        self._discarding = False  # inside an over-long line: drop bytes until the next newline

    def _open(self):
        # Build the port closed, set DTR/RTS low before open() so the devkit's auto-reset circuit is
        # never pulsed (SPEC [R1]), then open it.
        ser = self.serial_factory()
        ser.baudrate = BAUDRATE
        ser.dtr = False
        ser.rts = False
        ser.port = self.port
        ser.open()
        return ser

    def send(self, line: str) -> bool:
        """Write one line, opening the port first if needed. On a serial error close the port and
        return False; the caller waits next_backoff() before trying again."""
        try:
            if self.ser is None:
                self.ser = self._open()
                log(f"opened {self.port}")
            self.ser.write(line.encode("ascii"))
        except SERIAL_ERRORS as exc:
            log(f"serial {self.port}: {exc}")
            self.close()
            return False
        self.failures = 0
        return True

    def read_acks(self) -> list[int]:
        """Read whatever the board has sent, without waiting, and return the counts of its complete
        "ACK count=<n>" lines (the whole line must match; log lines are ignored). On a serial error close
        the port and return []."""
        if self.ser is None:
            return []
        try:
            waiting = self.ser.in_waiting
            data = self.ser.read(waiting) if waiting > 0 else b""
        except SERIAL_ERRORS as exc:
            log(f"serial {self.port}: {exc}")
            self.close()
            return []
        acks = []
        *lines, rest = bytes(data).split(b"\n")
        for i, chunk in enumerate(lines):
            if i == 0:
                line, discard = bytes(self._rx) + chunk, self._discarding
                self._rx.clear()
                self._discarding = False
                if discard:
                    continue
            else:
                line = chunk
            m = ACK_RE.fullmatch(line[:-1] if line.endswith(b"\r") else line)
            if m:
                acks.append(int(m.group(1)))
        self._rx += rest  # while discarding, this is dropped with the rest of the over-long line
        if len(self._rx) > RX_LINE_MAX:
            self._rx.clear()
            self._discarding = True
        return acks

    def next_backoff(self) -> float:
        delay = BACKOFF_S[min(self.failures, len(BACKOFF_S) - 1)]
        self.failures += 1
        return delay

    def close(self) -> None:
        self._rx.clear()
        self._discarding = False
        ser, self.ser = self.ser, None
        if ser is not None:
            try:
                ser.close()
            except SERIAL_ERRORS:
                pass


def run(port: Optional[str], fetch: Callable[[], Any], *, interval: float = DEFAULT_INTERVAL,
        dry_run: bool = False, once: bool = False,
        serial_factory: Callable[[], Any] = default_serial_factory,
        sleep: Callable[[float], None] = time.sleep, now: Callable[[], datetime] = utc_now,
        max_polls: Optional[int] = None, out=None) -> int:
    """The bridge loop. `max_polls` (tests only) stops after that many polls. Returns the exit code."""
    out = out if out is not None else sys.stdout
    link = None if dry_run else SerialLink(port, serial_factory)
    polls = 0
    try:
        while max_polls is None or polls < max_polls:
            polls += 1
            line = poll_once(fetch, now)
            if line is not None and (dry_run or once):
                out.write(line)
                out.flush()
            if line is not None and link is not None and not link.send(line):
                if once:
                    return 1
                sleep(link.next_backoff())
                continue
            if link is not None:
                for count in link.read_acks():
                    log(f"board acknowledged count={count}")
            if once:
                return 0
            sleep(interval)
    finally:
        if link is not None:
            link.close()
    return 0


def positive_float(text: str) -> float:
    value = float(text)
    if not value > 0:
        raise argparse.ArgumentTypeError("must be > 0")
    return value


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Send the factory's status to the ESP32-S3 status light.")
    parser.add_argument("--port", default=os.environ.get("STATUS_LIGHT_PORT"),
                        help="serial port of the board's UART USB port, e.g. COM5 (default: $STATUS_LIGHT_PORT)")
    parser.add_argument("--url", default=DEFAULT_URL, help=f"status URL (default: {DEFAULT_URL})")
    parser.add_argument("--interval", type=positive_float, default=DEFAULT_INTERVAL,
                        help="seconds between polls (default: 2)")
    parser.add_argument("--once", action="store_true", help="poll once, print the line and exit")
    parser.add_argument("--dry-run", action="store_true", help="print lines instead of opening a port")
    args = parser.parse_args(argv)
    if not args.port and not args.dry_run:
        parser.error("--port is required (or set STATUS_LIGHT_PORT), unless --dry-run is given")

    try:
        return run(args.port, lambda: fetch_status(args.url), interval=args.interval,
                   dry_run=args.dry_run, once=args.once)
    except KeyboardInterrupt:  # run()'s finally has already closed the port
        return 0


if __name__ == "__main__":
    sys.exit(main())
