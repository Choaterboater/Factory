#!/usr/bin/env python3
"""Golden-path project templates for the Factory (stdlib only).

Templates live in ``templates/<id>/``. Each one holds a ``template.toml``
manifest, the project files, and ``.github/workflows/ci.yml`` -- a
*workflow template* that is rendered into the repository's root
``.github/workflows/`` with the project path substituted, because GitHub only
runs workflows from the repository root.

Python API::

    list_templates() -> list[dict]
    load_template(kind) -> dict
    render(text, vars) -> str
    scaffold(kind, dest, vars, repo_root=None, force=False, standalone=False) -> Path
    verify(kind, keep=False) -> dict

CLI::

    factory templates list
    factory new <kind> [dest] --name X --customer Y [--description D]
                              [--repo-root R] [--standalone] [--force]
    factory templates verify <kind>|all [--keep] [--json]

(``python factory_templates.py ...`` still works through the root shim.)
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path, PurePosixPath

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - Python < 3.11
    tomllib = None

from . import config

ROOT = config.CHECKOUT
TEMPLATES_DIR = ROOT / "templates"
MANIFEST = "template.toml"
WORKFLOW_TEMPLATE = PurePosixPath(".github/workflows/ci.yml")
# Placeholders are only substituted for these names, so other ``{{ ... }}``
# text (GitHub Actions ``${{ matrix.os }}``, JSX ``style={{ ... }}``) is left alone.
PLACEHOLDERS = (
    "project_name", "project_title", "project_module", "customer",
    "description", "project_path", "project_glob", "workflow_file",
    "workflow_name", "template",
)
_PLACEHOLDER_RE = re.compile(r"\{\{\s*(" + "|".join(PLACEHOLDERS) + r")\s*\}\}")
_SKIP_NAMES = {MANIFEST, "node_modules", "__pycache__", ".venv", "dist", ".pytest_cache", ".pio"}


class TemplateError(Exception):
    pass


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.strip().lower()).strip("-")
    if not slug:
        raise TemplateError(f"cannot make a slug from {value!r}")
    return slug


def _clean_text(value: str) -> str:
    """Make free text safe to drop into JSON, TOML, YAML, JSX, PowerShell and code strings."""
    value = re.sub(r"\s+", " ", value or "").strip()
    value = value.replace("\\", "/").replace('"', "'").replace("`", "'")
    value = value.replace("{", "(").replace("}", ")")
    return re.sub(r"[<>$]", "", value)


def _load_toml(path: Path) -> dict:
    if tomllib is None:  # pragma: no cover
        raise TemplateError("Python 3.11+ is required to read template.toml")
    with open(path, "rb") as fh:
        return tomllib.load(fh)


def load_template(kind: str, templates_dir: Path | None = None) -> dict:
    tdir = Path(templates_dir or TEMPLATES_DIR) / kind
    manifest = tdir / MANIFEST
    if not manifest.is_file():
        known = ", ".join(t["id"] for t in list_templates(templates_dir)) or "none"
        raise TemplateError(f"unknown template {kind!r} (known: {known})")
    meta = _load_toml(manifest)
    for key in ("name", "description", "kind", "commands"):
        if key not in meta:
            raise TemplateError(f"{manifest}: missing required key {key!r}")
    meta["id"] = kind
    meta["path"] = tdir
    return meta


def list_templates(templates_dir: Path | None = None) -> list[dict]:
    """Return manifest metadata for every template, sorted by id."""
    base = Path(templates_dir or TEMPLATES_DIR)
    if not base.is_dir():
        return []
    return [load_template(p.name, base) for p in sorted(base.iterdir())
            if (p / MANIFEST).is_file()]


def render(text: str, variables: dict) -> str:
    """Replace known ``{{placeholder}}`` names; unknown names are left untouched."""
    def sub(match: re.Match) -> str:
        name = match.group(1)
        return str(variables[name]) if name in variables else match.group(0)
    return _PLACEHOLDER_RE.sub(sub, text)


def find_repo_root(start: Path) -> Path | None:
    for p in [start, *start.parents]:
        if (p / ".git").exists():
            return p
    return None


def build_vars(kind: str, variables: dict, dest: Path, repo_root: Path | None) -> dict:
    raw_name = variables.get("project_name") or variables.get("name") or dest.name
    raw_customer = variables.get("customer") or "internal"
    name = slugify(raw_name)
    out = {
        "project_name": name,
        "project_title": _clean_text(variables.get("project_title") or raw_name),
        "project_module": name.replace("-", "_") if name[0].isalpha() else "app_" + name.replace("-", "_"),
        "customer": slugify(raw_customer),
        "description": _clean_text(variables.get("description") or f"{raw_name} for {raw_customer}"),
        "template": kind,
    }
    if repo_root is not None:
        rel = dest.resolve().relative_to(repo_root.resolve()).as_posix()
        out["project_path"] = rel
        out["project_glob"] = f"{rel}/**"
        wf = f"{out['customer']}-{name}.yml"
        out["workflow_file"] = f".github/workflows/{wf}"
    else:
        out["project_path"] = "."
        out["project_glob"] = "**"
        out["workflow_file"] = ".github/workflows/ci.yml"
    out["workflow_name"] = f"{out['customer']}/{name}"
    return out


def _iter_template_files(tdir: Path):
    for path in sorted(tdir.rglob("*")):
        rel = path.relative_to(tdir)
        if any(part in _SKIP_NAMES for part in rel.parts) or not path.is_file():
            continue
        yield path, PurePosixPath(rel.as_posix())


def _write(src: Path, dst: Path, variables: dict) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        text = src.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        shutil.copyfile(src, dst)
        return
    with open(dst, "w", encoding="utf-8", newline="") as fh:
        fh.write(render(text, variables))


def scaffold(kind: str, dest, vars: dict | None = None, repo_root=None,
             force: bool = False, standalone: bool = False,
             templates_dir: Path | None = None) -> Path:
    """Render template ``kind`` into ``dest`` and emit its CI workflow.

    If ``dest`` is inside a git repository (or ``repo_root`` is given) the
    workflow goes to ``<repo_root>/.github/workflows/<customer>-<project>.yml``
    filtered to the project path. With ``standalone=True`` (or when no
    enclosing repo is found) it goes to ``dest/.github/workflows/ci.yml``.
    Returns the project directory.
    """
    meta = load_template(kind, templates_dir)
    dest = Path(dest).resolve()
    if dest.exists() and any(dest.iterdir()) and not force:
        raise TemplateError(f"{dest} exists and is not empty (use force=True)")
    if standalone:
        root = None
    elif repo_root:
        root = Path(repo_root).resolve()
    else:
        root = find_repo_root(dest if dest.exists() else dest.parent)
    if root is not None and root == dest:
        root = None  # scaffolding a standalone repo at its own root
    if root is not None and not dest.is_relative_to(root):
        raise TemplateError(f"{dest} is not inside repo root {root}")
    variables = build_vars(kind, vars or {}, dest, root)

    for src, rel in _iter_template_files(meta["path"]):
        if rel == WORKFLOW_TEMPLATE:
            continue
        target = dest.joinpath(*[render(p, variables) for p in rel.parts])
        _write(src, target, variables)

    wf_src = meta["path"] / WORKFLOW_TEMPLATE
    if wf_src.is_file():
        wf_dst = (root or dest) / variables["workflow_file"]
        if wf_dst.exists() and not force:
            raise TemplateError(f"workflow {wf_dst} already exists")
        _write(wf_src, wf_dst, variables)

    commands = {k: render(v, variables) for k, v in meta["commands"].items()}
    record = {
        "template": kind,
        "kind": meta["kind"],
        "vars": variables,
        "commands": commands,
        "requires": meta.get("requires", []),
        "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    (dest / ".factory").mkdir(parents=True, exist_ok=True)
    (dest / ".factory" / "project.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return dest


# --------------------------------------------------------------- verification
VERIFY_STEPS = ("install", "build", "test")


def _venv_env(project: Path) -> dict:
    venv = project / ".venv"
    subprocess.run([sys.executable, "-m", "venv", str(venv)], check=True)
    bindir = venv / ("Scripts" if os.name == "nt" else "bin")
    env = os.environ.copy()
    env["VIRTUAL_ENV"] = str(venv)
    env["PATH"] = str(bindir) + os.pathsep + env.get("PATH", "")
    env.pop("PYTHONHOME", None)
    return env


def pio_env(env: dict, project: Path) -> dict:
    """Environment for a PlatformIO build of ``project``: pio on PATH (a ``pip install --user`` puts it
    where a service's PATH does not look), and git fenced into the project and into the ESP-IDF package.
    ESP-IDF asks git to describe both folders and the build fails when a folder above either one is a
    repository git cannot describe (an empty ``git init`` in the home folder is enough)."""
    env = dict(env)
    exe = "pio.exe" if os.name == "nt" else "pio"
    home = Path.home()
    core = Path(env.get("PLATFORMIO_CORE_DIR") or home / ".platformio")
    if not shutil.which("pio", path=env.get("PATH")):
        spots = [core / "penv" / ("Scripts" if os.name == "nt" else "bin"), home / ".local" / "bin"]
        if env.get("APPDATA"):
            spots += sorted((Path(env["APPDATA"]) / "Python").glob("Python*/Scripts"), reverse=True)
        found = next((d for d in spots if (d / exe).is_file()), None)
        if found:
            env["PATH"] = str(found) + os.pathsep + env.get("PATH", "")
    fences = [str(Path(project).resolve().parent), str(core / "packages"), env.get("GIT_CEILING_DIRECTORIES", "")]
    env["GIT_CEILING_DIRECTORIES"] = os.pathsep.join(f for f in fences if f)
    return env


def verify(kind: str, keep: bool = False, workdir=None, steps=VERIFY_STEPS) -> dict:
    """Scaffold ``kind`` into a temp dir and run its install/build/test commands."""
    meta = load_template(kind)
    base = Path(workdir or tempfile.mkdtemp(prefix=f"factory-verify-{kind}-"))
    project = base / f"demo-{kind}"
    scaffold(kind, project, {"name": f"demo-{kind}", "customer": "acme",
                             "description": f"Verification build of {kind}"}, standalone=True)
    env = _venv_env(project) if meta.get("runtime") == "python" else os.environ.copy()
    if meta.get("runtime") == "platformio":
        env = pio_env(env, project)
    env.setdefault("CI", "1")
    results = {"kind": kind, "project": str(project), "steps": []}
    for step in steps:
        cmd = meta["commands"].get(step)
        if not cmd:
            continue
        started = time.time()
        proc = subprocess.run(cmd, shell=True, cwd=project, env=env,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              text=True, encoding="utf-8", errors="replace")
        results["steps"].append({"step": step, "cmd": cmd, "rc": proc.returncode,
                                 "seconds": round(time.time() - started, 1),
                                 "tail": proc.stdout[-4000:]})
        if proc.returncode != 0:
            break
    results["ok"] = all(s["rc"] == 0 for s in results["steps"]) and len(results["steps"]) > 0
    if not keep:
        shutil.rmtree(base, ignore_errors=True)
    return results


# ------------------------------------------------------------------------ CLI
def main(argv=None, prog="factory templates") -> int:
    ap = argparse.ArgumentParser(prog=prog, description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", help="list templates")
    p_new = sub.add_parser("new", help="scaffold a project from a template")
    p_new.add_argument("kind")
    p_new.add_argument("dest", nargs="?", help="default: projects/<customer>/<name>")
    p_new.add_argument("--name", required=True)
    p_new.add_argument("--customer", default="internal")
    p_new.add_argument("--description", default="")
    p_new.add_argument("--repo-root", help="repo whose .github/workflows gets the CI file")
    p_new.add_argument("--standalone", action="store_true",
                       help="treat dest as its own repo (workflow at dest/.github/workflows/ci.yml)")
    p_new.add_argument("--force", action="store_true")
    p_ver = sub.add_parser("verify", help="scaffold into a temp dir and run install/build/test")
    p_ver.add_argument("kind", help="template id or 'all'")
    p_ver.add_argument("--keep", action="store_true", help="keep the temp project")
    p_ver.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    try:
        if args.cmd == "list":
            for t in list_templates():
                print(f"{t['id']:<20} {t['kind']:<12} {t['description']}")
            return 0
        if args.cmd == "new":
            dest = args.dest or config.projects_dir() / slugify(args.customer) / slugify(args.name)
            path = scaffold(args.kind, dest, {"name": args.name, "customer": args.customer,
                                              "description": args.description},
                            repo_root=args.repo_root, force=args.force,
                            standalone=args.standalone)
            record = json.loads((path / ".factory" / "project.json").read_text(encoding="utf-8"))
            print(f"created {path}")
            print(f"workflow {record['vars']['workflow_file']}")
            for step, cmd in record["commands"].items():
                print(f"  {step:<8} {cmd}")
            return 0
        if args.cmd == "verify":
            kinds = [t["id"] for t in list_templates()] if args.kind == "all" else [args.kind]
            results = []
            for kind in kinds:
                res = verify(kind, keep=args.keep)
                results.append(res)
                if not args.json:
                    status = "PASS" if res["ok"] else "FAIL"
                    steps = ", ".join(f"{s['step']}={'ok' if s['rc'] == 0 else s['rc']} ({s['seconds']}s)"
                                      for s in res["steps"])
                    print(f"{status} {kind}: {steps}", flush=True)
                    if not res["ok"] and res["steps"]:
                        print(res["steps"][-1]["tail"])
            if args.json:
                print(json.dumps(results, indent=2))
            return 0 if all(r["ok"] for r in results) else 1
    except TemplateError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 1


if __name__ == "__main__":
    sys.exit(main())
