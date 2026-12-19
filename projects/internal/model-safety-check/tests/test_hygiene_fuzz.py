import random
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

from fixtures import example_gguf, kv_str, valid_safetensors
from model_safety_check.cli import main
from model_safety_check.core import scan_file
from model_safety_check.findings import SEVERITIES

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "model_safety_check"


def test_c02_no_dependencies_and_no_dangerous_code():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert project["dependencies"] == []
    banned_import = re.compile(r"^\s*(import|from)\s+(jinja2|pickle|torch|numpy)\b", re.M)
    banned_call = re.compile(r"\b(eval|exec)\s*\(")
    for path in SRC.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert not banned_import.search(text), path
        assert not banned_call.search(text), path


def test_c03_help_lists_commands(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--help"])
    assert exc.value.code == 0
    out = capsys.readouterr().out
    for cmd in ("scan", "lock", "verify", "extract-template"):
        assert cmd in out
    assert "greet" not in out and "report" not in out


def test_c03_version(capsys):
    with pytest.raises(SystemExit):
        main(["--version"])
    assert capsys.readouterr().out.strip().endswith("0.1.0")
    proc = subprocess.run([sys.executable, "-m", "model_safety_check", "--version"],
                          capture_output=True, text=True, check=True)
    assert proc.stdout.strip().endswith("0.1.0")
    exe = shutil.which("model-safety-check")
    if exe:
        proc = subprocess.run([exe, "--version"], capture_output=True, text=True, check=True)
        assert proc.stdout.strip().endswith("0.1.0")


def _mutations(base: bytes, rng: random.Random, n: int):
    for _ in range(n):
        data = bytearray(base)
        if rng.random() < 0.3:
            data = data[: rng.randrange(len(data) + 1)]
        for _ in range(rng.randint(1, 8)):
            if data:
                data[rng.randrange(min(512, len(data)))] = rng.randrange(256)
        yield bytes(data)


@pytest.mark.parametrize("name,base", [
    ("m.gguf", example_gguf(kv=[kv_str("tokenizer.chat_template", "{{ x }}"),
                                kv_str("general.name", "demo")])),
    ("m.safetensors", valid_safetensors(metadata={"format": "pt"})),
])
def test_c11_fuzz_never_raises(tmp_path, name, base):
    rng = random.Random(1234)
    path = tmp_path / name
    verdicts = set()
    for blob in _mutations(base, rng, 2000):
        path.write_bytes(blob)
        result = scan_file(path, name)
        assert result.verdict in SEVERITIES
        verdicts.add(result.verdict)
    assert len(verdicts) > 1


def test_c37_readme():
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    for needle in ("scan", "lock", "verify", "extract-template", "--accept-incomplete",
                   "gguf-radar", "Root0ne", "CC BY 4.0", "pip install model-safety-check==0.1.0",
                   "scan --lock", "--sarif", '"ignore"', "| 2 |"):
        assert needle in text, needle
