"""Download nestest.nes and nestest.log (Kevin Horton's CPU test) into tests/data/.

These are third-party test files, so they're downloaded at test time instead of being stored in the repo.
"""
import hashlib
import pathlib
import sys
import urllib.request

BASE = "https://raw.githubusercontent.com/christopherpow/nes-test-roms/master/other/"
FILES = ["nestest.nes", "nestest.log"]


def main() -> int:
    dest = pathlib.Path(__file__).resolve().parent.parent / "tests" / "data"
    dest.mkdir(parents=True, exist_ok=True)
    for name in FILES:
        target = dest / name
        if target.exists():
            continue
        with urllib.request.urlopen(BASE + name, timeout=30) as r:
            data = r.read()
        target.write_bytes(data)
        print(f"{name}: {len(data)} bytes sha256={hashlib.sha256(data).hexdigest()[:16]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
