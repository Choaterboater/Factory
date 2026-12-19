# Agent guide: spam-filter-into-scanner

FastAPI REST API for customer `internal`. Python >= 3.11, src layout, package `spam_filter_into_scanner`.

## Commands (run from this directory)

- Install: `python -m pip install -e ".[dev]"` (use a `.venv`)
- Lint: `python -m ruff check .` (`--fix` to auto-fix)
- Test: `python -m pytest -q`
- Run: `python -m uvicorn spam_filter_into_scanner.main:app --reload`

Always run lint and test before you commit; CI runs the same commands.

## How to extend

- **New resource**: add Pydantic models in `models.py`, a store/repository class, and routes in
  `main.py` (or an `APIRouter` module under `src/spam_filter_into_scanner/routers/` once there are several).
  Declare `response_model` and status codes on every route.
- **Persistence**: replace `ItemStore` with a repository backed by SQLite (`sqlite3`) or
  SQLAlchemy. Keep the same interface so tests only need a fixture change.
- **Config**: read settings from environment variables (consider `pydantic-settings`); never commit secrets.
- **Tests**: one test module per router in `tests/`; use the `client` fixture pattern in
  `tests/test_api.py` so each test gets fresh state. Cover the happy path, validation (422) and 404s.
- **Dependencies**: add runtime deps to `[project].dependencies`, test/lint tools to the `dev` extra.

## Conventions

- Type-annotate everything; keep handlers thin and put logic in plain functions/classes.
- Return proper HTTP status codes; raise `HTTPException` for client errors.
- Don't rename the package or move `src/` without updating `pyproject.toml`.
- CI for this project lives in the repository root under `.github/workflows/` (path-filtered).
