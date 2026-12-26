"""Raw JSON-RPC-over-stdio probe of an MCP server command, with hard timeouts.

stdout and stderr are drained by their own threads (Windows cannot `select` on pipes), so the main
thread only ever waits on a queue with a deadline and can never hang on a silent server.
"""

from __future__ import annotations

import json
import queue
import subprocess
import threading
import time
from collections.abc import Sequence

from mcp_pack_check_packaging.checks import (
    FAIL,
    PASS,
    SKIP,
    WARN,
    Row,
    check_description,
    check_schema,
)

STDERR_TAIL_LINES = 20
MAX_TOOL_PAGES = 20
CLIENT_INFO = {"name": "mcp-pack-check", "version": "0.1.0"}

_EOF = object()


class _StepError(Exception):
    """A request failed (timeout, error response, process exit). Message is the reason."""


class _Server:
    def __init__(self, cmd: Sequence[str], env: dict[str, str] | None) -> None:
        self.proc = subprocess.Popen(
            list(cmd),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
        )
        self.messages: queue.Queue[object] = queue.Queue()
        self.stdout_lines: list[str] = []
        self.stderr_lines: list[str] = []
        self._next_id = 0
        self._out = threading.Thread(target=self._read_stdout, daemon=True)
        self._err = threading.Thread(target=self._read_stderr, daemon=True)
        self._out.start()
        self._err.start()

    # -- reader threads -------------------------------------------------
    def _read_stdout(self) -> None:
        assert self.proc.stdout is not None
        try:
            for raw in self.proc.stdout:
                line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
                self.stdout_lines.append(line)
                try:
                    msg = json.loads(line)
                except ValueError:
                    continue
                if isinstance(msg, dict):
                    self.messages.put(msg)
        except (OSError, ValueError):
            pass
        finally:
            self.messages.put(_EOF)

    def _read_stderr(self) -> None:
        assert self.proc.stderr is not None
        try:
            for raw in self.proc.stderr:
                self.stderr_lines.append(raw.decode("utf-8", errors="replace").rstrip("\r\n"))
        except (OSError, ValueError):
            pass

    # -- protocol -------------------------------------------------------
    def send(self, msg: dict) -> None:
        assert self.proc.stdin is not None
        data = (json.dumps(msg) + "\n").encode("utf-8")
        try:
            self.proc.stdin.write(data)
            self.proc.stdin.flush()
        except (OSError, ValueError) as exc:
            raise _StepError(f"could not write to server stdin ({exc.__class__.__name__})") from exc

    def request(self, method: str, params: dict, timeout: float) -> dict:
        self._next_id += 1
        req_id = self._next_id
        self.send({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params})
        deadline = time.monotonic() + timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise _StepError(f"timeout: no reply to {method} within {timeout:g}s")
            try:
                msg = self.messages.get(timeout=remaining)
            except queue.Empty:
                continue
            if msg is _EOF:
                self.messages.put(_EOF)  # keep EOF visible to later requests
                raise _StepError(f"server closed stdout before replying to {method}")
            assert isinstance(msg, dict)
            if msg.get("id") != req_id or "method" in msg:
                continue  # notification, log message or server->client request
            if "error" in msg:
                err = msg["error"]
                if isinstance(err, dict):
                    raise _StepError(f"error response: {err.get('code')} {err.get('message')}")
                raise _StepError(f"error response: {err!r}")
            result = msg.get("result")
            if not isinstance(result, dict):
                raise _StepError(f"{method} result is not an object")
            return result

    # -- shutdown -------------------------------------------------------
    def exit_code_if_done(self, wait: float) -> int | None:
        try:
            return self.proc.wait(timeout=wait)
        except subprocess.TimeoutExpired:
            return None

    def stderr_tail(self) -> list[str]:
        self._err.join(timeout=0.5)
        return [ln for ln in self.stderr_lines if ln.strip()][-STDERR_TAIL_LINES:]

    def kill(self) -> None:
        if self.proc.poll() is None:
            self.proc.kill()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                pass

    def close_stdin(self) -> None:
        try:
            assert self.proc.stdin is not None
            self.proc.stdin.close()
        except OSError:
            pass

    def finish_readers(self) -> None:
        self._out.join(timeout=2)
        self._err.join(timeout=2)
        for pipe in (self.proc.stdout, self.proc.stderr):
            try:
                if pipe is not None:
                    pipe.close()
            except OSError:
                pass


def _failure_detail(server: _Server, reason: str) -> str:
    code = server.exit_code_if_done(wait=2.0)
    parts = [reason]
    if code is not None:
        parts[0] += f" (process exited, exit code {code})"
    tail = server.stderr_tail()
    if tail:
        parts.append("stderr tail:")
        parts.extend(tail)
    return "\n".join(parts)


def _clean_exit_row(server: _Server, exit_timeout: float) -> Row:
    server.close_stdin()
    start = time.monotonic()
    code = server.exit_code_if_done(wait=exit_timeout)
    if code is None:
        server.kill()
        server.finish_readers()
        return Row("clean-exit", FAIL, f"did not exit within {exit_timeout:g}s (killed)")
    took = time.monotonic() - start
    server.finish_readers()
    if code != 0:
        detail = f"exit code {code}"
        tail = server.stderr_tail()
        if tail:
            detail += "\nstderr tail:\n" + "\n".join(tail)
        return Row("clean-exit", FAIL, detail)
    if any("Traceback" in ln for ln in server.stderr_lines):
        return Row("clean-exit", FAIL, "Traceback in stderr\n" + "\n".join(server.stderr_tail()))
    return Row("clean-exit", PASS, f"exit code 0 in {took:.2f}s after stdin closed")


def _stdout_clean_row(server: _Server) -> Row:
    for line in server.stdout_lines:
        if not line.strip():
            continue
        try:
            ok = isinstance(json.loads(line), dict)
        except ValueError:
            ok = False
        if not ok:
            return Row("stdout-clean", FAIL, f"non-JSON-RPC line on stdout: {line[:120]}")
    count = sum(1 for ln in server.stdout_lines if ln.strip())
    return Row("stdout-clean", PASS, f"{count} JSON-RPC lines")


def probe(
    cmd: Sequence[str],
    env: dict[str, str] | None = None,
    timeout: float = 20.0,
    exit_timeout: float = 10.0,
    protocol_version: str = "2025-06-18",
) -> list[Row]:
    """Start `cmd`, run initialize / initialized / tools/list, check tools, then close stdin.

    Returns rows: initialize, tools/list, schema:<tool>..., description:<tool>..., clean-exit, stdout-clean.
    The process is always gone (exited or killed) when this returns.
    """
    try:
        server = _Server(cmd, env)
    except OSError as exc:
        reason = f"could not start {cmd[0]!r}: {exc}"
        return [
            Row("initialize", FAIL, reason),
            Row("tools/list", SKIP, "skipped: initialize failed"),
            Row("clean-exit", FAIL, "process never started"),
            Row("stdout-clean", SKIP, "skipped: process never started"),
        ]

    rows: list[Row] = []
    try:
        try:
            init = server.request(
                "initialize",
                {
                    "protocolVersion": protocol_version,
                    "capabilities": {},
                    "clientInfo": CLIENT_INFO,
                },
                timeout,
            )
        except _StepError as exc:
            rows.append(Row("initialize", FAIL, _failure_detail(server, str(exc))))
            rows.append(Row("tools/list", SKIP, "skipped: initialize failed"))
        else:
            info = init.get("serverInfo") if isinstance(init.get("serverInfo"), dict) else {}
            rows.append(
                Row(
                    "initialize",
                    PASS,
                    f"protocol {init.get('protocolVersion')}, server {info.get('name', '?')} {info.get('version', '')}".rstrip(),
                )
            )
            rows.extend(_list_and_check_tools(server, timeout))
        rows.append(_clean_exit_row(server, exit_timeout))
        rows.append(_stdout_clean_row(server))
    finally:
        server.kill()
        server.finish_readers()
    return rows


def _list_and_check_tools(server: _Server, timeout: float) -> list[Row]:
    try:
        server.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        tools: list[dict] = []
        cursor: str | None = None
        for _ in range(MAX_TOOL_PAGES):
            params = {"cursor": cursor} if cursor else {}
            result = server.request("tools/list", params, timeout)
            page = result.get("tools")
            if not isinstance(page, list):
                raise _StepError("tools/list result has no 'tools' array")
            tools.extend(t for t in page if isinstance(t, dict))
            cursor = result.get("nextCursor")
            if not cursor:
                break
    except _StepError as exc:
        return [Row("tools/list", FAIL, _failure_detail(server, str(exc)))]

    if not tools:
        return [Row("tools/list", WARN, "0 tools")]
    rows = [Row("tools/list", PASS, f"{len(tools)} tools")]
    names = [str(t.get("name", f"#{i}")) for i, t in enumerate(tools)]
    for name, tool in zip(names, tools, strict=True):
        status, detail = check_schema(tool.get("inputSchema"))
        rows.append(Row(f"schema:{name}", status, detail))
    for name, tool in zip(names, tools, strict=True):
        status, detail = check_description(tool.get("description"))
        rows.append(Row(f"description:{name}", status, detail))
    return rows
