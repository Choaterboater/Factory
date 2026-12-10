"""Imported first by every test module: point FACTORY_HOME at a throwaway directory before any factory
module computes paths, so tests never write registry.json, factory.db or agents/ into the real home
(e.g. D:\\factory). Tests that need their own home still patch FACTORY_HOME on top of this."""
import atexit
import os
import shutil
import tempfile

HOME = tempfile.mkdtemp(prefix="factory-test-home-")
os.environ["FACTORY_HOME"] = HOME
os.environ.pop("FACTORY_DB", None)
atexit.register(shutil.rmtree, HOME, ignore_errors=True)
