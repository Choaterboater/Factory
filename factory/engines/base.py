"""Common engine interface: one coding-agent CLI run = prompt in, EngineResult out.

Engines run with full access (no permission prompts, no sandbox) by design: the factory's agents
are meant to do everything a developer could on this machine."""
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

MISSING = 127  # exit code reported when the engine's CLI is not installed


@dataclass
class EngineResult:
    engine: str
    model: str | None
    exit_code: int
    output: str
    duration_secs: float
    usage: dict = field(default_factory=dict)  # token counts etc., when the CLI reports them
    cost_usd: float | None = None
    error: str = ""  # stderr tail, "not installed", "timeout after Ns"
    timed_out: bool = False
    command: list = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.exit_code == 0 and not self.timed_out

    @property
    def status(self) -> str:
        if self.exit_code == MISSING and not self.output:
            return "missing-engine"
        return "timeout" if self.timed_out else ("ok" if self.exit_code == 0 else "failed")

    def to_dict(self) -> dict:
        return {**asdict(self), "ok": self.ok, "status": self.status}


class Engine:
    """Subclass and set name/binary/default_model, then implement command(); override parse() to
    pull usage/cost out of structured CLI output. Prompts go over stdin when the CLI supports it
    (prompt_via_stdin) so long prompts dodge the Windows 32k command-line limit."""

    name = "base"
    binary = ""
    default_model: str | None = None
    prompt_via_stdin = True
    max_arg_prompt = 24_000  # longer argv prompts are written to a file the agent is told to read

    def __init__(self, binary: str | None = None, extra_args: list | None = None):
        self.binary = binary or self.binary
        self.extra_args = list(extra_args or [])

    def executable(self) -> str | None:
        return shutil.which(self.binary)

    def available(self) -> bool:
        return self.executable() is not None

    def command(self, prompt: str, model: str | None, cwd: str) -> list:
        """CLI arguments after the executable. Include the prompt only when prompt_via_stdin is False."""
        raise NotImplementedError

    def effort_args(self, effort: str | None) -> list:
        """CLI arguments selecting reasoning effort (low|medium|high|xhigh|max); [] when unsupported."""
        return []

    def parse(self, stdout: str, stderr: str) -> tuple[str, dict, float | None]:
        """Return (output text, usage dict, cost in USD or None)."""
        return stdout.strip(), {}, None

    def activity(self, line: str, stream: str = "stdout") -> str | None:
        """Turn one raw output line into a human-readable live-log line (None hides it). Engines
        with structured streams (claude stream-json) override this."""
        line = line.rstrip()
        return line if line.strip() else None

    def run(self, prompt: str, cwd: str | os.PathLike | None = None, model: str | None = None,
            timeout: float | None = None, env: dict | None = None,
            log: str | os.PathLike | None = None, effort: str | None = None) -> EngineResult:
        model = model or self.default_model
        cwd = str(cwd or os.getcwd())
        exe = self.executable()
        if not exe:
            return EngineResult(self.name, model, MISSING, "", 0.0,
                                error=f"{self.binary} CLI not found on PATH; install it or pick another engine")
        if not self.prompt_via_stdin and len(prompt) > self.max_arg_prompt:
            prompt = _prompt_file(prompt, cwd)
        args = self.command(prompt, model, cwd)
        eff = self.effort_args(effort) if effort else []
        if args and args[-1] == "-":  # keep the stdin marker last
            args = [*args[:-1], *eff, "-"]
        else:
            args = [*args, *eff]
        args += self.extra_args
        stdin = prompt if self.prompt_via_stdin else None
        started = time.monotonic()
        live = LiveLog(log, self) if log else None
        try:
            if live:
                live.note(f"$ {self.binary} " + " ".join("<prompt>" if a == prompt else a for a in args)[:300])
            code, out, err, timed_out = run_process([exe, *args], cwd, stdin, timeout, {**os.environ, **(env or {})},
                                                    on_line=live.line if live else None)
            if live:
                live.note(f"■ exit {code}" + (" (timed out)" if timed_out else "")
                          + f" after {time.monotonic() - started:.0f}s")
        finally:
            if live:
                live.close()
        text, usage, cost = self.parse(out, err)
        return EngineResult(self.name, model, code, text, round(time.monotonic() - started, 2), usage, cost,
                            error=(f"timeout after {timeout}s\n" if timed_out else "") + _tail(err),
                            timed_out=timed_out,
                            command=[self.binary, *("<prompt>" if a == prompt else a for a in args)])


def _tail(text: str, lines: int = 40) -> str:
    return "\n".join((text or "").strip().splitlines()[-lines:])


def _prompt_file(prompt: str, cwd: str) -> str:
    d = os.path.join(cwd, ".factory")
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, f"prompt-{int(time.time() * 1000)}.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write(prompt)
    return f"Your full instructions are in {path}. Read that file first and follow it exactly."


class LiveLog:
    """Append-only, flushed-per-line transcript of a running engine, read by the dashboard while the
    run is in flight. Lines are "HH:MM:SS <text>"."""

    def __init__(self, path, engine: Engine):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.engine = engine
        self.lock = threading.Lock()
        self.f = open(self.path, "a", encoding="utf-8", errors="replace")

    def note(self, text: str):
        with self.lock:
            if self.f.closed:
                return
            for part in str(text).splitlines() or [""]:
                self.f.write(f"{time.strftime('%H:%M:%S')} {part}\n")
            self.f.flush()

    def line(self, stream: str, raw: str):
        try:
            text = self.engine.activity(raw, stream)
        except Exception:  # a formatter bug must never kill the run
            text = raw.rstrip()
        if text:
            self.note(text)

    def close(self):
        with self.lock:
            self.f.close()


def run_process(cmd: list, cwd: str, stdin: str | None, timeout: float | None, env: dict, on_line=None):
    """Run cmd, return (exit code, stdout, stderr, timed_out). Output is read line by line so
    `on_line(stream, line)` can follow the run live. On timeout the whole process tree is killed (npm
    .cmd shims spawn node children that would otherwise keep running)."""
    kw = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if sys.platform == "win32" else {"start_new_session": True}
    p = subprocess.Popen(cmd, cwd=cwd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         text=True, encoding="utf-8", errors="replace", **kw)
    chunks = {"stdout": [], "stderr": []}

    def pump(stream, name):
        for line in iter(stream.readline, ""):
            chunks[name].append(line)
            if on_line:
                try:
                    on_line(name, line)
                except Exception:
                    pass
        stream.close()

    def feed():
        try:
            if stdin:
                p.stdin.write(stdin)
            p.stdin.close()
        except (OSError, ValueError):
            pass

    threads = [threading.Thread(target=pump, args=(p.stdout, "stdout"), daemon=True),
               threading.Thread(target=pump, args=(p.stderr, "stderr"), daemon=True),
               threading.Thread(target=feed, daemon=True)]
    for t in threads:
        t.start()
    timed_out = False
    try:
        p.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        _kill_tree(p)
        p.wait()
    for t in threads:
        t.join(timeout=10)
    code = p.returncode if p.returncode is not None else -9
    return code, "".join(chunks["stdout"]), "".join(chunks["stderr"]), timed_out


def _kill_tree(p: subprocess.Popen):
    try:
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
        else:
            os.killpg(p.pid, signal.SIGKILL)
    except (OSError, ProcessLookupError):
        p.kill()
