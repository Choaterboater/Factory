"""Pure check functions: no processes, no filesystem writes."""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

import jsonschema
from jsonschema.validators import validator_for

PASS = "PASS"
FAIL = "FAIL"
WARN = "WARN"
SKIP = "SKIP"

MAX_DESCRIPTION_BYTES = 1024

# Variables the server process inherits from the parent; everything else is dropped.
ENV_ALLOWLIST = (
    "PATH",
    "SYSTEMROOT",
    "WINDIR",
    "COMSPEC",
    "TEMP",
    "TMP",
    "TMPDIR",
    "HOME",
    "USERPROFILE",
    "LANG",
)


@dataclass
class Row:
    """One line of the result table."""

    name: str
    status: str
    detail: str = ""

    def as_dict(self) -> dict[str, str]:
        return {"name": self.name, "status": self.status, "detail": self.detail}


def read_scripts(pyproject: Path) -> dict[str, str]:
    """Return `[project.scripts]` of a pyproject.toml (empty dict if absent).

    Raises `tomllib.TOMLDecodeError` / `OSError` for unreadable files; the CLI turns those into exit 2.
    """
    with open(pyproject, "rb") as fh:
        data = tomllib.load(fh)
    project = data.get("project")
    if not isinstance(project, dict):
        return {}
    scripts = project.get("scripts")
    if not isinstance(scripts, dict):
        return {}
    return {str(k): str(v) for k, v in scripts.items()}


def pick_script(scripts: dict[str, str], name: str | None) -> tuple[str, str, str | None]:
    """Choose the console script to test. Returns (status, detail, chosen-name-or-None)."""
    if not scripts:
        return FAIL, "no [project.scripts] entry declared in pyproject.toml", None
    if name is not None:
        if name not in scripts:
            return FAIL, f"--script {name!r} not in [project.scripts] ({', '.join(scripts)})", None
        return PASS, f"{name} = {scripts[name]}", name
    if len(scripts) > 1:
        return FAIL, f"several scripts declared, pass --script NAME: {', '.join(scripts)}", None
    (only,) = scripts
    return PASS, f"{only} = {scripts[only]}", only


def check_schema(schema: object) -> tuple[str, str]:
    """Validate a tool `inputSchema`: JSON Schema meta-schema (2020-12 default) plus an object root."""
    if schema is None:
        return FAIL, "inputSchema missing/null"
    if not isinstance(schema, dict):
        return FAIL, f"inputSchema must be an object, got {type(schema).__name__}"
    try:
        cls = validator_for(schema, default=jsonschema.Draft202012Validator)
        cls.check_schema(schema)
    except jsonschema.SchemaError as exc:
        first = str(exc.message).splitlines()[0] if exc.message else str(exc).splitlines()[0]
        return FAIL, f"invalid JSON Schema: {first}"[:200]
    if schema.get("type") != "object":
        return FAIL, 'root type must be "object"'
    return PASS, "valid JSON Schema, object root"


def check_description(desc: object) -> tuple[str, str]:
    """A tool description must be a non-empty string of at most 1024 UTF-8 bytes."""
    if not isinstance(desc, str) or desc == "":
        return FAIL, "missing"
    size = len(desc.encode("utf-8"))
    if size > MAX_DESCRIPTION_BYTES:
        return FAIL, f"{size} bytes > {MAX_DESCRIPTION_BYTES}"
    return PASS, f"{size} bytes"


def minimal_env(extra: dict[str, str] | None = None, base: dict[str, str] | None = None) -> dict[str, str]:
    """Environment for the server process: allow-listed parent vars, utf-8 IO, plus `extra`."""
    src = os.environ if base is None else base
    env: dict[str, str] = {}
    upper = {k.upper(): k for k in src}
    for key in ENV_ALLOWLIST:
        real = upper.get(key)
        if real is not None:
            env[key] = src[real]
    env["PYTHONIOENCODING"] = "utf-8"
    env.update(extra or {})
    return env
