# Agent guide: scripts-reship-pending-py

Python CLI for customer `internal`. Python >= 3.11, stdlib only at runtime (argparse), package
`scripts_reship_pending_py`, console script `scripts-reship-pending-py`.

## Commands (run from this directory)

- Install: `python -m pip install -e ".[dev]"` (use a `.venv`)
- Lint: `python -m ruff check .`
- Test: `python -m pytest -q`
- Run: `scripts-reship-pending-py --help`

## How to extend

- **New subcommand**: write the logic as a pure function in `core.py` (or a new module), then add a
  `_cmd_<name>(args) -> int` handler and a `sub.add_parser(...)` block in `cli.py`.
  Return exit codes (0 ok, 1 failure, 2 usage error); don't call `sys.exit` inside handlers.
- Offer `--json` on anything another program or agent might consume; keep human output on stdout and
  errors on stderr.
- **Tests**: test `core` functions directly and drive the CLI through `main([...])` with `capsys`/`tmp_path`.
- **Dependencies**: stay stdlib-only unless a library clearly pays for itself; if you add one, put it in
  `[project].dependencies`.
- Keep it cross-platform: use `pathlib`, no shell-specific behaviour. CI runs on Linux and Windows.

CI for this project lives in the repository root under `.github/workflows/` (path-filtered).
