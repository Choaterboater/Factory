"""Fixture server. The entry point in pyproject.toml misspells `main` as `mian` on purpose."""

import sys


def main() -> None:
    for _line in sys.stdin:
        pass
