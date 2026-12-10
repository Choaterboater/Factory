# {{project_title}}

{{description}}

Customer: **{{customer}}** · Template: `api-fastapi` (Python FastAPI REST API)

## Quick start

```sh
python -m venv .venv && . .venv/bin/activate   # Windows: .venv\Scripts\activate
python -m pip install -e ".[dev]"
python -m uvicorn {{project_module}}.main:app --reload --port 8000
```

Open http://localhost:8000/docs for the interactive OpenAPI UI.

| Task  | Command |
|-------|---------|
| Lint  | `python -m ruff check .` |
| Test  | `python -m pytest -q` |
| Run   | `python -m uvicorn {{project_module}}.main:app --reload` |

## Endpoints

| Method | Path | Description |
|--------|------|-------------|
| GET | `/health` | Liveness probe |
| GET | `/items` | List items |
| POST | `/items` | Create an item (`{"name": "...", "notes": "..."}`) |
| GET | `/items/{id}` | Fetch one item |
| DELETE | `/items/{id}` | Delete an item |

## Layout

```
src/{{project_module}}/main.py    # FastAPI app and routes
src/{{project_module}}/models.py  # Pydantic request/response models
src/{{project_module}}/store.py   # in-memory storage (swap for a database)
tests/                            # pytest + FastAPI TestClient
```
