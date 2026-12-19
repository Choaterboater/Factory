import json
from pathlib import Path

from model_safety_check.cli import main


def run(capsys, *args) -> tuple[int, str, str]:
    code = main([str(a) for a in args])
    cap = capsys.readouterr()
    return code, cap.out, cap.err


def scan_json(capsys, *args) -> tuple[int, dict]:
    code, out, _ = run(capsys, "scan", *args, "--json")
    return code, json.loads(out)


def checks(report: dict, include_ignored: bool = False) -> set[str]:
    return {f["check"] for f in report["findings"] if include_ignored or not f["ignored"]}


def write(path: Path, data: bytes | str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, str):
        path.write_bytes(data.encode("utf-8"))
    else:
        path.write_bytes(data)
    return path
