"""Put a firmware build on a board from the dashboard: ``pio run -t upload``, then the board's serial output.

Each build has at most one job (a flash, or a serial monitor). Its output goes to
$FACTORY_HOME/flash/<build id>.log in the same "HH:MM:SS text" lines as run transcripts, so the dashboard
shows it the same way. Jobs live in this process: a restart ends them and frees the port."""
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from contextlib import closing
from pathlib import Path

from . import config, live, state, templates
from .engines.base import LiveLog, _kill_tree

MONITOR_SECONDS = 30 * 60  # a forgotten monitor lets go of the port by itself
ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
NO_BOARD = ("No board on USB. Plug it in with a data cable; if it still does not show up, hold BOOT while "
            "plugging it in.")


class FlashError(RuntimeError):
    pass


class Job:
    def __init__(self, bid: int, action: str, port: str, task_id=None):
        self.bid, self.action, self.port, self.task_id = bid, action, port, task_id
        self.stop = threading.Event()
        self.proc = None
        self.done = False
        self.thread = None


_jobs: dict = {}
_lock = threading.Lock()


def log_path(bid: int) -> Path:
    return config.home() / "flash" / f"{int(bid)}.log"


def folder(build: dict):
    """Where this build's PlatformIO project is: its worktree while that exists (the compiled firmware is
    still there, so a flash is quick), else the merged copy under projects/. None when it is not firmware."""
    spots = [build.get("dir"), config.projects_dir() / str(build.get("customer")) / str(build.get("project"))]
    return next((Path(d) for d in spots if d and (Path(d) / "platformio.ini").is_file()), None)


def ports() -> list:
    """USB serial ports, which is where a dev board shows up. [] when there are none."""
    try:
        from serial.tools import list_ports
    except ImportError:
        return []
    return [{"port": p.device, "name": p.description or p.device}
            for p in sorted(list_ports.comports(), key=lambda p: p.device) if p.vid is not None]


def baud(projdir: Path) -> int:
    try:
        m = re.search(r"^\s*monitor_speed\s*=\s*(\d+)", (projdir / "platformio.ini").read_text(encoding="utf-8"), re.M)
    except OSError:
        m = None
    return int(m.group(1)) if m else 115200


def job(bid: int):
    """The build's running job, or None."""
    j = _jobs.get(int(bid))
    return j if j and not j.done else None


def view(build: dict):
    """What the build page shows for a firmware build (None for anything else)."""
    d = folder(build)
    if not d:
        return None
    j = job(build["id"])
    return {"folder": str(d), "ports": ports(), "job": j.action if j else None, "port": j.port if j else None,
            "building": build.get("status") == "running", "rows": live.rows_of(log_path(build["id"]), 400)}


def start(build: dict, action: str, port: str = "") -> Job:
    """Start a flash ("flash": upload, then watch the board) or a serial monitor ("monitor") for a build."""
    if action not in ("flash", "monitor"):
        raise FlashError(f"unknown board action: {action}")
    d = folder(build)
    if not d:
        raise FlashError("This build is not a PlatformIO firmware project.")
    if build.get("status") == "running":
        raise FlashError("This build is still on the line. Flash it when it has finished.")
    found = [p["port"] for p in ports()]
    if not found:
        raise FlashError(NO_BOARD)
    if port and port not in found:
        raise FlashError(f"{port} is not connected. Connected: {', '.join(found)}")
    port = port or found[0]
    bid = int(build["id"])
    with _lock:
        old = job(bid)
        if old and old.action == "flash":
            raise FlashError("A flash is already running for this build.")
        if old:  # a monitor holds the port the upload needs
            _end(old)
        log_path(bid).unlink(missing_ok=True)
        j = _jobs[bid] = Job(bid, action, port, build.get("task_id"))
        j.thread = threading.Thread(target=_work, args=(j, d), daemon=True, name=f"flash-{bid}")
        j.thread.start()
    return j


def stop(bid: int) -> bool:
    j = job(bid)
    if j:
        _end(j)
    return bool(j)


def _end(j: Job) -> None:
    j.stop.set()
    if j.proc and j.proc.poll() is None:
        _kill_tree(j.proc)
    if j.thread and j.thread is not threading.current_thread():
        j.thread.join(timeout=10)


def _work(j: Job, projdir: Path) -> None:
    log = LiveLog(log_path(j.bid), None)
    try:
        if j.action == "flash":
            rc = _upload(j, projdir, log.note)
            if j.stop.is_set():
                log.note("■ stopped")
                return
            if rc != 0:
                log.note(f"✗ upload failed (exit {rc})")
                _event(f"Flashing build #{j.bid} to {j.port} failed (exit {rc})", j, level="warning")
                return
            log.note(f"✓ flashed to {j.port}")
            _event(f"Build #{j.bid} flashed to the board on {j.port}", j)
        _watch(j, baud(projdir), log.note)
    except Exception as ex:  # the job thread must always leave a reason in the log
        log.note(f"✗ {ex}")
    finally:
        j.done = True
        log.close()


def _spawn(cmd: list, cwd: Path, env: dict):
    kw = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if sys.platform == "win32" else {"start_new_session": True}
    return subprocess.Popen(cmd, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", **kw)


def _upload(j: Job, projdir: Path, note) -> int:
    env = templates.pio_env(os.environ.copy(), projdir)
    exe = shutil.which("pio", path=env.get("PATH"))
    if not exe:
        raise FlashError("PlatformIO is not installed: pip install platformio")
    note(f"$ pio run -t upload --upload-port {j.port}")
    j.proc = _spawn([exe, "run", "-t", "upload", "--upload-port", j.port], projdir, env)
    for line in j.proc.stdout:
        if line.strip():
            note(ANSI.sub("", line.rstrip()))
    return j.proc.wait()


def _open_port(port: str, speed: int, stop: threading.Event, tries: int = 20):
    """Open the serial port. Right after a flash the board restarts and its USB port is gone for a moment,
    and another program (a bridge script, another monitor) may hold it."""
    import serial
    for n in range(tries):
        try:
            return serial.Serial(port, speed, timeout=0.3)
        except serial.SerialException:
            if n == tries - 1 or stop.wait(0.5):
                raise


def _watch(j: Job, speed: int, note) -> None:
    try:
        import serial  # noqa: F401
    except ImportError:
        note("✗ The serial monitor needs pyserial: pip install pyserial")
        return
    note(f"● watching {j.port} at {speed} baud")
    try:
        s = _open_port(j.port, speed, j.stop)
    except Exception as ex:
        if not j.stop.is_set():
            note(f"✗ could not open {j.port}: {ex}. Close whatever else is using the port (a bridge script, another monitor).")
        return
    until, buf = time.time() + MONITOR_SECONDS, b""
    try:
        while not j.stop.is_set() and time.time() < until:
            buf += s.read(4096)
            *lines, buf = buf.split(b"\n")
            if len(buf) > 2000:  # binary noise with no newline in it
                lines, buf = [*lines, buf], b""
            for raw in lines:
                note(ANSI.sub("", raw.decode("utf-8", errors="replace").rstrip("\r")))
        note("■ monitor stopped" if j.stop.is_set() else "■ monitor stopped after 30 minutes")
    except Exception as ex:
        note(f"✗ lost the board on {j.port}: {ex}")
    finally:
        s.close()


def _event(message: str, j: Job, level: str = "info") -> None:
    try:
        with closing(state.open_db()) as conn:
            state.event(conn, message, kind="flash", task_id=j.task_id, level=level)
    except Exception:
        pass
