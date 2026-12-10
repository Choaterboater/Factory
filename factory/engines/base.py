"""Common engine interface: one coding-agent CLI run = prompt in, EngineResult out.

Engines run with full access (no permission prompts, no sandbox) by design: the factory's agents
are meant to do everything a developer could on this machine."""
import os
import shutil
import signal
import subprocess
import sys
import time
from dataclasses import asdict, dataclass, field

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

    def parse(self, stdout: str, stderr: str) -> tuple[str, dict, float | None]:
        """Return (output text, usage dict, cost in USD or None)."""
        return stdout.strip(), {}, None

    def run(self, prompt: str, cwd: str | os.PathLike | None = None, model: str | None = None,
            timeout: float | None = None, env: dict | None = None) -> EngineResult:
        model = model or self.default_model
        cwd = str(cwd or os.getcwd())
        exe = self.executable()
        if not exe:
            return EngineResult(self.name, model, MISSING, "", 0.0,
                                error=f"{self.binary} CLI not found on PATH; install it or pick another engine")
        if not self.prompt_via_stdin and len(prompt) > self.max_arg_prompt:
            prompt = _prompt_file(prompt, cwd)
        args = [*self.command(prompt, model, cwd), *self.extra_args]
        stdin = prompt if self.prompt_via_stdin else None
        started = time.monotonic()
        code, out, err, timed_out = run_process([exe, *args], cwd, stdin, timeout, {**os.environ, **(env or {})})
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


def run_process(cmd: list, cwd: str, stdin: str | None, timeout: float | None, env: dict):
    """Run cmd, return (exit code, stdout, stderr, timed_out). On timeout the whole process tree is
    killed (npm .cmd shims spawn node children that would otherwise keep running)."""
    kw = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if sys.platform == "win32" else {"start_new_session": True}
    p = subprocess.Popen(cmd, cwd=cwd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         text=True, encoding="utf-8", errors="replace", **kw)
    try:
        out, err = p.communicate(stdin, timeout=timeout)
        return p.returncode, out or "", err or "", False
    except subprocess.TimeoutExpired:
        _kill_tree(p)
        out, err = p.communicate()
        return (p.returncode if p.returncode is not None else -9), out or "", err or "", True


def _kill_tree(p: subprocess.Popen):
    try:
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
        else:
            os.killpg(p.pid, signal.SIGKILL)
    except (OSError, ProcessLookupError):
        p.kill()
