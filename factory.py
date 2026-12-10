#!/usr/bin/env python3
"""Shim so `python factory.py <command>` keeps working from a checkout; the code is in factory/."""
import sys

from factory.cli import main

if __name__ == "__main__":
    sys.exit(main())
