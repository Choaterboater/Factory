"""Release 2 guards (SPEC AC 1 and 15): release-1 tests and code are only added to, never changed.

These compare against the release-1 commit with git. They skip when git or that commit is not
available (for example a shallow CI checkout).
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
RELEASE1 = "e17e401"
OLD_TESTS = ["tests/test_acceptance.py", "tests/test_core.py", "tests/test_cli.py"]
PROTECTED_FUNCS = ("audit", "_classify", "_duplicates", "_pair", "format_text")


def _git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)


def _need_release1() -> None:
    if shutil.which("git") is None:
        pytest.skip("git not installed")
    if _git("cat-file", "-e", f"{RELEASE1}^{{commit}}").returncode != 0:
        pytest.skip(f"commit {RELEASE1} not available (shallow clone?)")


# AC1: pre-existing tests unchanged
def test_ac1_release1_tests_unchanged():
    _need_release1()
    d = _git("diff", RELEASE1, "--", *OLD_TESTS)
    assert d.returncode == 0, d.stderr
    assert d.stdout == ""


# AC15: core.py diff adds lines only
def test_ac15_core_diff_adds_only():
    _need_release1()
    d = _git("diff", RELEASE1, "--", "src/registry_audit/core.py")
    assert d.returncode == 0, d.stderr
    removed = [ln for ln in d.stdout.splitlines() if ln.startswith("-") and not ln.startswith("---")]
    assert removed == []


# AC15: release-1 function bodies are byte-identical
def test_ac15_protected_functions_identical():
    _need_release1()
    old = _git("show", f"{RELEASE1}:./src/registry_audit/core.py")
    assert old.returncode == 0, old.stderr
    new = (ROOT / "src" / "registry_audit" / "core.py").read_text(encoding="utf-8")

    def body(src: str, name: str) -> str:
        lines = src.replace("\r\n", "\n").split("\n")
        start = next(i for i, ln in enumerate(lines) if ln.startswith(f"def {name}("))
        end = next(
            (j for j in range(start + 1, len(lines)) if lines[j] and not lines[j][0].isspace()),
            len(lines),
        )
        return "\n".join(lines[start:end]).rstrip()

    for name in PROTECTED_FUNCS:
        assert body(new, name) == body(old.stdout, name), name


# AC15's "no drive paths or live-registry literal in tests" half is enforced for every test file
# (this one included) by release 1's test_acceptance.py::test_ac2_test_count_and_no_live_registry.
