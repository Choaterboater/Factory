# PlatformIO pre-build hook: regenerate src/cartdb_gen.c from ../carts.json.
import pathlib
import subprocess
import sys

Import("env")  # noqa: F821  (provided by PlatformIO/SCons)

fw = pathlib.Path(env["PROJECT_DIR"])  # noqa: F821
root = fw.parent
subprocess.check_call([sys.executable, str(root / "tools" / "gen_cartdb.py"),
                       str(root / "carts.json"), str(fw / "src" / "cartdb_gen.c")])
