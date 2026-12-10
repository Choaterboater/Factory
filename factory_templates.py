#!/usr/bin/env python3
"""Compatibility shim: templates live in factory.templates (`factory templates ...`, `factory new ...`)."""
import sys

from factory import templates as _templates

if __name__ == "__main__":
    sys.exit(_templates.main(prog="factory_templates.py"))
sys.modules[__name__] = _templates  # `import factory_templates` is factory.templates
