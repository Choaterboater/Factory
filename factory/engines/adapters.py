"""Engine adapters for the coding-agent CLIs, all in full-access mode."""
import json
import re
import time

from .base import Engine, EngineResult


class ClaudeEngine(Engine):
    """Claude Code on the user's Claude subscription. `claude -p` reads the prompt from stdin;
    --output-format json yields a single result object carrying total_cost_usd and usage."""

    name, binary, default_model = "claude", "claude", "opus"

    def command(self, prompt, model, cwd):
        return ["-p", "--dangerously-skip-permissions", "--output-format", "json", *(["--model", model] if model else [])]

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


class CodexEngine(Engine):
    """OpenAI Codex CLI. `codex exec -` reads the prompt from stdin; the final message goes to
    stdout and a "tokens used" line to stderr."""

    name, binary, default_model = "codex", "codex", None

    def command(self, prompt, model, cwd):
        return ["exec", "--dangerously-bypass-approvals-and-sandbox", "--skip-git-repo-check", "-C", cwd,
                *(["-m", model] if model else []), "-"]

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

    def run(self, prompt, cwd=None, model=None, timeout=None, env=None):
        started = time.monotonic()
        self.calls.append({"prompt": prompt, "cwd": cwd, "model": model, "timeout": timeout})
        out = self.reply(prompt, cwd) if self.reply else self.output
        return EngineResult(self.name, model or self.default_model, self.exit_code, out,
                            round(time.monotonic() - started, 3), dict(self.usage), self.cost_usd, command=["fake"])
