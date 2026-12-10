#!/usr/bin/env python3
"""Compatibility shim: the CRM lives in factory.crm (`factory crm ...`)."""
import sys

from factory import crm as _crm

if __name__ == "__main__":
    sys.exit(_crm.main(prog="factory_crm.py"))
sys.modules[__name__] = _crm  # `import factory_crm` is factory.crm, so mock.patch targets stay valid
