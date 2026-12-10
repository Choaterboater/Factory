"""Engine adapters for the coding-agent CLIs, all in full-access mode."""
import json
import os
import re
import time

from .base import Engine, EngineResult


TOOL_ARG_KEYS = ("command", "file_path", "path", "pattern", "url", "query", "description", "prompt", "skill")


def _clip(text, n=220):
    text = " ".join(str(text).split())
    return text if len(text) <= n else text[:n - 1] + "…"


def _tool_summary(name, args):
    if not isinstance(args, dict):
        return name
    if name == "TodoWrite" and isinstance(args.get("todos"), list):
        todos = args["todos"]
        now = next((t.get("content") for t in todos if isinstance(t, dict) and t.get("status") == "in_progress"), "")
        done = sum(1 for t in todos if isinstance(t, dict) and t.get("status") == "completed")
        return f"TodoWrite {done}/{len(todos)} done" + (f" · now: {_clip(now, 120)}" if now else "")
    for k in TOOL_ARG_KEYS:
        if args.get(k):
            return f"{name} {_clip(args[k], 200)}"
    return name


class ClaudeEngine(Engine):
    """Claude Code on the user's Claude subscription. `claude -p` reads the prompt from stdin;
    --output-format stream-json (needs --verbose) emits one JSON event per step, so the dashboard can
    follow the run live; the last event is the result object carrying total_cost_usd and usage."""

    name, binary, default_model = "claude", "claude", "opus"

    def command(self, prompt, model, cwd):
        return ["-p", "--dangerously-skip-permissions", "--output-format", "stream-json", "--verbose",
                *(["--model", model] if model else [])]

    def effort_args(self, effort):
        return ["--effort", effort]

    def activity(self, line, stream="stdout"):
        if stream != "stdout":
            return super().activity(line, stream)
        try:
            ev = json.loads(line)
        except ValueError:
            return super().activity(line, stream)
        if not isinstance(ev, dict):
            return None
        kind = ev.get("type")
        if kind == "system" and ev.get("subtype") == "init":
            return f"● session started · {ev.get('model') or ''}".rstrip(" ·")
        if kind == "assistant":
            out = []
            for block in (ev.get("message") or {}).get("content") or []:
                if block.get("type") == "text" and block.get("text", "").strip():
                    out.append("💬 " + _clip(block["text"], 600))
                elif block.get("type") == "tool_use":
                    out.append("▸ " + _tool_summary(block.get("name", "tool"), block.get("input")))
            return "\n".join(out) or None
        if kind == "user":
            out = []
            for block in (ev.get("message") or {}).get("content") or []:
                if isinstance(block, dict) and block.get("type") == "tool_result":
                    body = block.get("content")
                    if isinstance(body, list):
                        body = " ".join(b.get("text", "") for b in body if isinstance(b, dict))
                    first = next((ln for ln in str(body or "").splitlines() if ln.strip()), "")
                    out.append(("  ✗ " if block.get("is_error") else "  ↳ ") + _clip(first, 160))
            return "\n".join(out) or None
        if kind == "result" or "total_cost_usd" in ev:
            cost = ev.get("total_cost_usd")
            return (f"✓ finished · {ev.get('num_turns', '?')} turns"
                    + (f" · ${cost:.2f}" if isinstance(cost, (int, float)) else "")
                    + (" · error" if ev.get("is_error") else ""))
        return None

    def parse(self, stdout, stderr):
        for line in reversed(stdout.strip().splitlines()):
            try:
                data = json.loads(line)
            except ValueError:
                continue
            if isinstance(data, dict) and "result" in data:
                usage = dict(data.get("usage") or {})
                for k in ("num_turns", "duration_ms", "session_id", "is_error"):
                    if k in data:
                        usage[k] = data[k]
                return str(data.get("result") or ""), usage, data.get("total_cost_usd")
        return stdout.strip(), {}, None


class CopilotEngine(Engine):
    """GitHub Copilot CLI. The prompt must be an argument (-p); --allow-all grants tools, paths and
    URLs, -s prints only the agent's answer."""

    name, binary, default_model = "copilot", "copilot", None
    prompt_via_stdin = False

    def command(self, prompt, model, cwd):
        return ["-p", prompt, "--allow-all-tools", "--allow-all", "--no-ask-user", "-s",
                *(["--model", model] if model else [])]

    def effort_args(self, effort):
        return ["--reasoning-effort", effort]


class CodexEngine(Engine):
    """OpenAI Codex CLI. `codex exec -` reads the prompt from stdin; the final message goes to
    stdout and a "tokens used" line to stderr."""

    name, binary, default_model = "codex", "codex", None

    def command(self, prompt, model, cwd):
        return ["exec", "--dangerously-bypass-approvals-and-sandbox", "--skip-git-repo-check", "-C", cwd,
                *(["-m", model] if model else []), "-"]

    def effort_args(self, effort):
        return ["-c", f"model_reasoning_effort={'high' if effort in ('xhigh', 'max') else effort}"]

    def parse(self, stdout, stderr):
        m = re.search(r"tokens used[:\s]+([\d,]+)", f"{stderr}\n{stdout}", re.I)
        return stdout.strip(), ({"total_tokens": int(m.group(1).replace(",", ""))} if m else {}), None


class FakeEngine(Engine):
    """In-process engine for tests and dry runs: records prompts, returns a canned result."""

    name, binary, default_model = "fake", "", "fake-model"

    def __init__(self, output="done", exit_code=0, cost_usd=None, usage=None, reply=None):
        super().__init__()
        self.output, self.exit_code, self.cost_usd, self.usage = output, exit_code, cost_usd, usage or {}
        self.reply = reply  # optional callable(prompt, cwd) -> str
        self.calls = []

    def available(self):
        return True

    def run(self, prompt, cwd=None, model=None, timeout=None, env=None, log=None, effort=None):
        started = time.monotonic()
        self.calls.append({"prompt": prompt, "cwd": cwd, "model": model, "timeout": timeout, "log": log,
                           "effort": effort})
        out = self.reply(prompt, cwd) if self.reply else self.output
        if log:
            os.makedirs(os.path.dirname(str(log)) or ".", exist_ok=True)
            with open(log, "a", encoding="utf-8") as f:
                f.writelines(f"{time.strftime('%H:%M:%S')} {ln}\n" for ln in str(out).splitlines())
        return EngineResult(self.name, model or self.default_model, self.exit_code, out,
                            round(time.monotonic() - started, 3), dict(self.usage), self.cost_usd, command=["fake"])
