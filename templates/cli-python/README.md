# {{project_title}}

{{description}}

Customer: **{{customer}}** · Template: `cli-python` (installable Python command-line tool)

## Quick start

```sh
python -m venv .venv && . .venv/bin/activate   # Windows: .venv\Scripts\activate
python -m pip install -e ".[dev]"
{{project_name}} greet World
{{project_name}} report . --pattern "*.py" --json
```

Without installing: `python -m {{project_module}} greet World` (from `src/`).

| Task | Command |
|------|---------|
| Lint | `python -m ruff check .` |
| Test | `python -m pytest -q` |

To ship a single file for a customer machine: `python -m pip install build && python -m build` produces a
wheel in `dist/` that installs with `pip install <wheel>` (or `pipx install <wheel>`).

## Layout

```
src/{{project_module}}/cli.py   # argparse wiring: one function per subcommand
src/{{project_module}}/core.py  # pure logic (tested directly)
tests/                          # pytest
```
