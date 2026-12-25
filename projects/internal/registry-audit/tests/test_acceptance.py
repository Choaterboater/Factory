"""Sentinel acceptance tests: one test per SPEC.md criterion, driven through the real
console script / ``python -m`` in a subprocess where the criterion is about the CLI."""

from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

from registry_audit.core import audit

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "tests" / "fixtures"
SNAP = FIX / "registry_2026-12-25.json"
SAMPLE = FIX / "registry_sample.json"
SNAP_SHA = "674a7248f3758ce0424634e393f7a42d58bb72aa3d2a38a1cfd4fc49aaebb8aa"
SNAP_SUMMARY = {"groups": 17, "repos": 61, "farm": 12, "transfer": 3, "rename": 1, "burst": 1,
                "duplicates": 4}
SAMPLE_SUMMARY = {"groups": 5, "repos": 18, "farm": 2, "transfer": 1, "rename": 1, "burst": 1,
                  "duplicates": 2}
HEADER = "17 groups / 61 repos: 12 farm, 3 transfer, 1 rename, 1 burst"


def _exe() -> str:
    found = shutil.which("registry-audit", path=str(Path(sys.executable).parent))
    found = found or shutil.which("registry-audit")
    if not found:
        pytest.skip("registry-audit console script not installed")
    return found


def run(*args: str, cwd: Path = ROOT) -> subprocess.CompletedProcess:
    return subprocess.run([_exe(), *args], cwd=cwd, capture_output=True, text=True,
                          encoding="utf-8", timeout=60)


def run_json(*args: str, cwd: Path = ROOT) -> dict:
    cp = run(*args, "--json", cwd=cwd)
    assert cp.returncode == 0, cp.stderr
    return json.loads(cp.stdout)


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


# AC1
def test_ac1_ruff_and_compileall():
    r = subprocess.run([sys.executable, "-m", "ruff", "check", "."], cwd=ROOT, capture_output=True)
    assert r.returncode == 0, r.stdout
    c = subprocess.run([sys.executable, "-m", "compileall", "-q", "src"], cwd=ROOT,
                       capture_output=True)
    assert c.returncode == 0


# AC2 (the "pytest exits 0" half is the suite run itself; here: count and no forbidden reads)
def test_ac2_test_count_and_no_live_registry():
    n = 0
    for f in (ROOT / "tests").glob("test_*.py"):
        text = f.read_text(encoding="utf-8")
        n += len(re.findall(r"^def test_", text, re.M))
        if f.name == Path(__file__).name:
            continue
        assert "D:/" not in text and "D:\\\\" not in text, f
        assert 'registry.json"' not in text, f
        for mod in ("urllib.request", "requests", "socket", "http.client"):
            assert f"import {mod}" not in text, f
    assert n >= 12


# AC3
def test_ac3_snapshot_json_summary():
    r = run_json("check", str(SNAP.relative_to(ROOT)))
    assert r["summary"] == SNAP_SUMMARY
    assert (r["rows"], r["skipped"], r["gap_s"]) == (691, 0, 5)
    assert "source" in r


# AC4
def test_ac4_snapshot_duplicates_exact():
    r = run_json("check", str(SNAP))
    got = sorted((d["kind"], d["keep"], d["drop"]) for d in r["duplicates"])
    want = sorted([
        ("transfer", "nvdriver/nvdriver", "QuixiAI/nvdriver"),
        ("rename", "wrong-nebula/sculta", "wrong-nebula/forma"),
        ("transfer", "larpcity/larp", "gamingwithhomie/larp"),
        ("transfer", "adaptyteam/paywall-expert", "ABurakk/paywall-expert"),
    ])
    assert got == want
    for d in r["duplicates"]:
        assert d["reasons"][0] == "same-created-second"


# AC5
def test_ac5_named_groups():
    r = run_json("check", str(SNAP))
    bursts = [g for g in r["groups"] if g["kind"] == "burst"]
    assert len(bursts) == 1
    assert bursts[0]["repos"] == ["xuejiy666-ai/assetcrypt", "xuejiy666-ai/xuejiyvm"]
    assert "same-owner-burst" in bursts[0]["reasons"]
    big = [g for g in r["groups"] if g["start"] == "2026-12-04T00:15:49Z"]
    assert len(big) == 1 and big[0]["size"] == 13
    assert big[0]["kind"] == "farm" and big[0]["span_s"] == 22
    flux = [g for g in r["groups"] if any("Flux-Local-Ai" in k for k in g["repos"])]
    assert len(flux) == 1
    assert (flux[0]["kind"], flux[0]["size"], flux[0]["span_s"]) == ("farm", 3, 6)
    weak = [g for g in r["groups"]
            if g["repos"] == ["narirysu1971/tallyforge", "specenlahi1972/clearspan"]]
    assert len(weak) == 1 and weak[0]["kind"] == "farm" and weak[0]["confidence"] == "weak"
    # every group carries the three base reasons; ordering contract
    for g in r["groups"]:
        assert g["reasons"][:3] == ["created-within-5s", f"distinct-owners:{g['owners']}",
                                    f"distinct-names:{g['names']}"]
        assert g["confidence"] == ({2: "weak"}.get(g["size"], "strong")
                                   if g["kind"] == "farm" else None)
    starts = [g["start"] for g in r["groups"]]
    assert starts == sorted(starts)


# AC6
def test_ac6_text_output():
    cp = run("check", str(SNAP))
    assert cp.returncode == 0
    lines = cp.stdout.splitlines()
    assert lines[0] == HEADER
    assert len(lines) - 1 >= 21


# AC7
@pytest.mark.parametrize("gap,groups,repos", [("0", 16, 34), ("10", 20, 72)])
def test_ac7_gap(gap, groups, repos):
    r = run_json("check", str(SNAP), "--gap", gap)
    assert (r["summary"]["groups"], r["summary"]["repos"]) == (groups, repos)
    assert r["gap_s"] == int(gap)


# AC8 (+ sample rows copied verbatim from the snapshot)
def test_ac8_sample():
    r = run_json("check", str(SAMPLE))
    assert r["summary"] == SAMPLE_SUMMARY
    blob = json.dumps(r["groups"]) + json.dumps(r["duplicates"])
    assert "teee000/Roll-JEPA" not in blob and "Valen-Team/open-skydive" not in blob
    snap = json.loads(SNAP.read_text(encoding="utf-8"))
    sample = json.loads(SAMPLE.read_text(encoding="utf-8"))
    assert len(sample) == 20
    for k, v in sample.items():
        assert snap[k] == v, k


# AC9
def test_ac9_read_only():
    st = SNAP.stat()
    before = (_sha(SNAP), st.st_mtime_ns, st.st_size)
    run_json("check", str(SNAP))
    run("check", str(SNAP))
    run_json("check", str(SNAP), "--gap", "0")
    run_json("check", str(SNAP), "--gap", "10")
    st = SNAP.stat()
    assert (_sha(SNAP), st.st_mtime_ns, st.st_size) == before
    assert before[0] == SNAP_SHA
    reg = json.loads(SNAP.read_text(encoding="utf-8"))
    ref = copy.deepcopy(reg)
    audit(reg)
    assert reg == ref


# AC10
@pytest.mark.parametrize("case", ["missing", "notjson", "list", "neggap"])
def test_ac10_usage_errors(tmp_path, case):
    if case == "missing":
        cp = run("check", str(tmp_path / "missing.json"))
    elif case == "neggap":
        cp = run("check", str(SAMPLE), "--gap", "-1")
    else:
        f = tmp_path / "x.json"
        f.write_text("not json" if case == "notjson" else "[1, 2]", encoding="utf-8")
        cp = run("check", str(f))
    assert cp.returncode == 2
    assert cp.stdout == ""
    assert cp.stderr.strip()


# AC11
def test_ac11_skipping():
    reg = {
        "a/no-created": {"stars": 1},
        "b/bad": {"created_at": "yesterday"},
        "nokey": {"created_at": "2026-12-01T00:00:00Z"},
        "c/nondict": [1, 2],
        "d/one": {"created_at": "2026-12-01T00:00:00Z"},
        "e/two": {"created_at": "2026-12-01T00:00:02Z"},
    }
    r = audit(reg)
    assert r["skipped"] == 4 and r["rows"] == 6
    assert r["summary"]["groups"] == 1


# AC12
def test_ac12_default_path(tmp_path):
    shutil.copyfile(SAMPLE, tmp_path / ("registry" + ".json"))
    r = run_json("check", cwd=tmp_path)
    assert r["summary"] == SAMPLE_SUMMARY


# AC13
def test_ac13_python_m():
    pm = subprocess.run([sys.executable, "-m", "registry_audit", "check", str(SAMPLE)], cwd=ROOT,
                        capture_output=True, text=True, encoding="utf-8")
    cs = run("check", str(SAMPLE))
    assert pm.returncode == 0 and cs.returncode == 0
    assert pm.stdout.splitlines()[0] == cs.stdout.splitlines()[0]
    assert pm.stdout.splitlines()[0] == "5 groups / 18 repos: 2 farm, 1 transfer, 1 rename, 1 burst"


# AC14
def test_ac14_help():
    cp = run("--help")
    assert cp.returncode == 0
    assert "check" in cp.stdout
    assert "greet" not in cp.stdout and "report" not in cp.stdout
    t = (ROOT / "tests" / "test_cli.py").read_text(encoding="utf-8")
    assert "file_report" not in t
    # Only a negative assertion (`"greet" not in out`) may mention greet; no import/call/subcommand.
    for line in t.splitlines():
        if "greet" in line:
            assert re.fullmatch(r'\s*assert "greet" not in \w+\s*', line), line


# AC15
def test_ac15_description_fixed():
    py = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    from registry_audit import __doc__ as doc
    from registry_audit.cli import DESCRIPTION
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    first_para = readme.split("\n\n")[1].strip()
    for text in (py["project"]["description"], doc.strip(), DESCRIPTION, first_para):
        assert text.endswith("."), text
        assert "different own" not in text.replace("different owners", "")
    skip = {"SPEC.md", "RESEARCH.md"}
    for p in ROOT.rglob("*"):
        rel = p.relative_to(ROOT).parts
        if not p.is_file() or p.name in skip or rel[0] in {".factory", ".venv", ".git",
                                                            ".pytest_cache", ".ruff_cache",
                                                            "research"}:
            continue
        if p.suffix not in {".py", ".md", ".toml", ".txt", ".yml", ".cfg"}:
            continue
        if p.name == Path(__file__).name:
            continue
        for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
            assert 'different own"' not in line, p
            assert not line.rstrip("\r").endswith("different own"), p


# AC16
def test_ac16_stdlib_only():
    py = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert py["project"]["dependencies"] == []
    for f in (ROOT / "src").rglob("*.py"):
        for line in f.read_text(encoding="utf-8").splitlines():
            m = re.match(r"\s*(?:from|import)\s+([A-Za-z_][\w.]*)", line)
            if not m:
                continue
            top = m.group(1).split(".")[0]
            assert top in sys.stdlib_module_names or top in {"registry_audit", "__future__"} \
                or m.group(1).startswith("."), (f, line)
            assert top not in {"requests", "http", "socket"} and "urllib" not in line, (f, line)


# AC17
def test_ac17_readme():
    t = (ROOT / "README.md").read_text(encoding="utf-8")
    for needle in ("check", "--json", "summary", "duplicates", "keep", "drop", "first_seen",
                   "680", "16 groups", "3 duplicates", "paywall-expert"):
        assert needle in t, needle
    assert re.search(r"\b0\b", t) and re.search(r"\b1\b", t) and re.search(r"\b2\b", t)
    assert "exit" in t.lower()


# Extra: independent oracle for clusters, re-derived without the package's grouping code.
def test_extra_independent_chain_count():
    from datetime import datetime
    reg = json.loads(SNAP.read_text(encoding="utf-8"))
    ts = sorted((datetime.fromisoformat(v["created_at"].replace("Z", "+00:00")), k)
                for k, v in reg.items())
    groups, cur = [], [ts[0]]
    for prev, nxt in zip(ts, ts[1:], strict=False):
        if (nxt[0] - prev[0]).total_seconds() <= 5:
            cur.append(nxt)
        else:
            groups.append(cur)
            cur = [nxt]
    groups.append(cur)
    multi = [g for g in groups if len(g) >= 2]
    assert len(multi) == 17 and sum(map(len, multi)) == 61
    assert os.environ.get("NO_NETWORK_SENTINEL", "1") == "1"
