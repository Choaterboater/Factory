"""AC 9-15, 19-21: trending/merge/scan/list/build/report with the spam score."""

import ast
import copy
import datetime as dt
import subprocess
import sys

import pytest

from conftest import CLEAN, EXPECTED, FLAGGED, ROOT
from factory import scanner


def _item(name, **kw):
    return {"name": name, "fork": False, "archived": False} | kw


def test_trending_keeps_bait_drops_structural(monkeypatch):
    items = [_item(".github"), _item("ok"), _item("f", fork=True), _item("a", archived=True),
             _item("Game-Trainer"), _item("mod-menu"), _item("x", description="Premium Account Unlocker")]
    monkeypatch.setattr(scanner, "gh_get", lambda path: {"items": items})
    assert [r["name"] for r in scanner.trending("daily", 10)] == ["ok", "Game-Trainer", "mod-menu", "x"]


API_REPO = {"full_name": "a/b", "name": "b", "html_url": "https://github.com/a/b", "clone_url": "https://github.com/a/b.git",
            "description": "A tool", "language": "Go", "stargazers_count": 5, "created_at": "2026-12-01T00:00:00Z",
            "license": None, "topics": [], "fork": False, "archived": False, "size": 3000}


def test_merge_stores_size_kb():
    e = scanner.merge({}, API_REPO, "daily", "2026-12-02T00:00:00+00:00")
    assert e["size_kb"] == 3000 and isinstance(e["size_kb"], int)
    assert e["size_mb"] == round(3000 / 1024)


def test_scan_scores_every_row_and_keeps_bait(monkeypatch):
    stale = {"periods": ["daily"], "stars": 50, "language": "C++", "description": "Valorant external cheat",
             "created_at": "2026-12-01T00:00:00Z"}
    bait = API_REPO | {"full_name": "c/Game-Trainer", "name": "Game-Trainer", "description": "FPS game trainer"}
    reg, saved = {"old/stale": stale}, []
    monkeypatch.setattr(scanner, "gh_get", lambda path: {"items": [API_REPO, bait]})
    monkeypatch.setattr(scanner, "load", lambda: reg)
    monkeypatch.setattr(scanner, "save", lambda r: saved.append(copy.deepcopy(r)))
    scanner.main(["scan", "--period", "daily"])
    out = saved[-1]
    assert set(out) == {"old/stale", "a/b", "c/Game-Trainer"}
    assert all("spam_score" in e and "spam_reasons" in e for e in out.values())
    assert "legacy-bait" in out["old/stale"]["spam_reasons"] and out["old/stale"]["spam_score"] >= 2
    assert "legacy-bait" in out["c/Game-Trainer"]["spam_reasons"]
    assert out["a/b"]["spam_score"] == 0


@pytest.fixture
def listed(sample, monkeypatch, capsys):
    saves = []
    monkeypatch.setattr(scanner, "load", lambda: sample)
    monkeypatch.setattr(scanner, "save", lambda r: saves.append(1))

    def run(*args):
        scanner.main(["list", *args])
        return capsys.readouterr().out.splitlines()

    run.saves = saves
    return run


def _names(lines):
    return [ln.split()[2] for ln in lines if "★" in ln]


def test_list_hides_spam_by_default(listed, sample):
    lines = listed()
    assert _names(lines) == sorted(CLEAN, key=lambda n: -sample[n]["stars"])
    assert lines[-1] == "hidden: 11 flagged as spam (factory list --all to show)"


def test_list_spam_shows_reasons(listed):
    lines = listed("--spam")
    assert set(_names(lines)) == FLAGGED and len(lines) == 11
    for ln in lines:
        assert ln.endswith(f"  [spam: {','.join(EXPECTED[ln.split()[2]][1])}]")


def test_list_all(listed):
    lines = listed("--all")
    assert set(_names(lines)) == set(EXPECTED) and len(lines) == 19
    assert not any(ln.startswith("hidden:") for ln in lines)


def test_list_spam_and_all_conflict(listed):
    with pytest.raises(SystemExit) as ex:
        listed("--spam", "--all")
    assert ex.value.code == 2


def test_list_row_format(listed, sample):
    e = sample["morluto/rea"]
    line = next(ln for ln in listed() if "morluto/rea" in ln)
    assert line == (f"{494687:>7}★ {1:>2}  {'morluto/rea':<45} {'TypeScript':<12} "
                    f"{','.join(e['periods']):<22} {','.join(e.get('capabilities') or []):<28} {e['description'][:70]}")


def test_list_saves_only_when_scores_change(listed):
    listed()
    listed()
    assert len(listed.saves) == 1


def _build(sample, monkeypatch, *args):
    calls = []

    def fake_run(cmd, *a, **k):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 1)  # "clone failed": nothing else runs

    monkeypatch.setattr(scanner, "load", lambda: sample)
    monkeypatch.setattr(scanner, "save", lambda r: None)
    monkeypatch.setattr(scanner.subprocess, "run", fake_run)
    scanner.main(["build", *args])
    return [c[-2] for c in calls if c[:2] == ["git", "clone"]]


def test_build_skips_spam_before_clone(sample, monkeypatch, capsys):
    cloned = _build(sample, monkeypatch, "--max", "100")
    urls = {sample[n]["clone_url"] for n in FLAGGED}
    assert cloned and not urls & set(cloned)
    assert len(cloned) == len(CLEAN)
    assert "skip   peroroti1973/biomewright (spam 4: owner-year,no-language,banner-readme)" in capsys.readouterr().out


def test_build_skipped_rows_do_not_count_toward_max(sample, monkeypatch):
    assert len(_build(sample, monkeypatch, "--max", "3")) == 3


def test_build_include_spam_clones_flagged(sample, monkeypatch):
    cloned = _build(sample, monkeypatch, "--max", "100", "--include-spam")
    assert sample["peroroti1973/biomewright"]["clone_url"] in cloned


def test_report_hides_spam(sample):
    for e in sample.values():
        e["periods"] = ["manual"]
    scanner.score_registry(sample)
    out = scanner.report(sample, 50, dt.date(2026, 12, 19))
    assert not [n for n in FLAGGED if n in out]
    assert all(n in out for n in CLEAN)
    assert out.splitlines()[2].endswith("· 11 hidden as spam")


def test_report_tolerates_unscored_rows(sample):
    out = scanner.report(sample, 50, dt.date(2026, 12, 19))
    assert "hidden as spam" not in out


@pytest.mark.parametrize("mod", ["scanner.py", "daemon.py"])
def test_stdlib_only(mod):
    tree = ast.parse((ROOT / "factory" / mod).read_text(encoding="utf-8"))
    roots = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            roots.add(node.module.split(".")[0])
    assert roots - set(sys.stdlib_module_names) - {"factory"} == set()

