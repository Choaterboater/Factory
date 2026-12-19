"""SPEC Part C criteria 27, 29, 30: project settings no other test pins (Sentinel)."""
import pathlib
import re
import subprocess

ROOT = pathlib.Path(__file__).resolve().parent.parent


def test_c27_ctest_timeout_300():
    text = (ROOT / "CMakeLists.txt").read_text(encoding="utf-8")
    assert re.search(r"set_tests_properties\(\s*core\s+PROPERTIES\s+TIMEOUT\s+300\s*\)", text)
    assert "core/src/jukebox.c" in text


def test_c29_firmware_untouched():
    proc = subprocess.run(["git", "diff", "--stat", "HEAD", "--", "firmware/"], cwd=ROOT, capture_output=True,
                          text=True, check=False)
    if proc.returncode != 0:   # not a git checkout (e.g. a source tarball): nothing to compare against
        return
    assert proc.stdout.strip() == ""
    untracked = subprocess.run(["git", "ls-files", "--others", "--exclude-standard", "--", "firmware/"], cwd=ROOT,
                               capture_output=True, text=True, check=False).stdout.strip()
    assert untracked == ""


def test_c30_pins_and_gitignore():
    req = (ROOT / "tools" / "requirements.txt").read_text(encoding="utf-8").split()
    assert "hypothesis==6.177.1" in req and "py65==1.2.0" in req
    assert ".hypothesis/" in (ROOT / ".gitignore").read_text(encoding="utf-8").split()
