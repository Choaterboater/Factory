"""Standalone entry point: reship every unshipped factory build.

Works without installing the package: puts ../src on sys.path and runs the reship subcommand.
Usage: python scripts/reship_pending.py --repo D:\\factory --dry-run
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from scripts_reship_pending_py.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main(["reship", *sys.argv[1:]]))
