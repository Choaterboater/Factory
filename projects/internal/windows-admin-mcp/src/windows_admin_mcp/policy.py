"""Allow-list policy for write actions, and the audit log (SPEC F5). Fails closed."""

from __future__ import annotations

import json
import logging
import os
import re
import sys
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

log = logging.getLogger(__name__)

SERVICE_ACTIONS = ("start_service", "stop_service", "restart_service")
STARTUP_ACTION = "set_startup_item_enabled"
ACTIONS = (*SERVICE_ACTIONS, STARTUP_ACTION)

SERVICE_NAME_RE = re.compile(r"^[A-Za-z0-9_.\- ]{1,256}$")
STARTUP_SOURCES = (
    "HKCU_Run",
    "HKLM_Run",
    "HKLM_Run32",
    "HKCU_RunOnce",
    "HKLM_RunOnce",
    "Startup_User",
    "Startup_Common",
)
ITEM_ID_RE = re.compile(r"^(?:" + "|".join(STARTUP_SOURCES) + r"):.{1,260}$", re.DOTALL)

_audit_lock = threading.Lock()


class PolicyError(ValueError):
    """The policy file is unusable; the server must start read-only."""


class AllowEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: str
    targets: list[str] = Field(min_length=1)

    @field_validator("action")
    @classmethod
    def _known_action(cls, value: str) -> str:
        if value not in ACTIONS:
            raise ValueError(f"unknown action {value!r}")
        return value

    @model_validator(mode="after")
    def _valid_targets(self) -> AllowEntry:
        for target in self.targets:
            if self.action in SERVICE_ACTIONS and not SERVICE_NAME_RE.match(target):
                raise ValueError(f"invalid service target {target!r} (no wildcards)")
            if self.action == STARTUP_ACTION and not ITEM_ID_RE.match(target):
                raise ValueError(f"invalid startup item target {target!r}")
        return self


class Policy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int
    allow: list[AllowEntry] = Field(default_factory=list)
    audit_log: str | None = None

    @field_validator("version")
    @classmethod
    def _version_one(cls, value: int) -> int:
        if value != 1:
            raise ValueError(f"unsupported version {value} (expected 1)")
        return value

    def targets(self, action: str) -> list[str]:
        return [t for entry in self.allow if entry.action == action for t in entry.targets]

    def allows_action(self, action: str) -> bool:
        return bool(self.targets(action))

    def is_allowed(self, action: str, target: str) -> bool:
        """Service names compare case-insensitively; startup item ids exactly."""
        if action in SERVICE_ACTIONS:
            wanted = target.casefold()
            return any(t.casefold() == wanted for t in self.targets(action))
        return target in self.targets(action)


READ_ONLY = Policy(version=1)


def load_policy(path: str | os.PathLike[str]) -> Policy:
    """Parse and validate a policy file. Raises PolicyError with the reason."""
    p = Path(path)
    try:
        raw = p.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise PolicyError(f"cannot read {p}: {exc.strerror or exc}") from exc
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise PolicyError(f"{p} is not valid JSON: {exc}") from exc
    try:
        return Policy.model_validate(data)
    except ValidationError as exc:
        first = exc.errors()[0]
        where = ".".join(str(x) for x in first.get("loc", ()))
        raise PolicyError(f"{p}: {where}: {first.get('msg')}") from exc


def load_policy_from_env() -> Policy:
    """Policy from WINDOWS_ADMIN_MCP_POLICY; read-only when unset or rejected (fail closed)."""
    path = os.environ.get("WINDOWS_ADMIN_MCP_POLICY")
    if not path:
        return READ_ONLY
    try:
        policy = load_policy(path)
    except PolicyError as exc:
        log.error("policy rejected: %s", exc)
        return READ_ONLY
    log.info("policy loaded from %s", path)
    return policy


def utc_now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def audit(policy: Policy, record: dict[str, Any]) -> None:
    """Append one JSON line to policy.audit_log, else WINDOWS_ADMIN_MCP_AUDIT_LOG, else stderr."""
    line = json.dumps({"ts": utc_now_iso(), **record}, ensure_ascii=False)
    target = policy.audit_log or os.environ.get("WINDOWS_ADMIN_MCP_AUDIT_LOG")
    with _audit_lock:
        if target:
            try:
                path = Path(target)
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("a", encoding="utf-8") as fh:
                    fh.write(line + "\n")
                return
            except OSError as exc:
                log.error("audit log %s not writable (%s); writing to stderr", target, exc)
        sys.stderr.write("audit " + line + "\n")
        sys.stderr.flush()
