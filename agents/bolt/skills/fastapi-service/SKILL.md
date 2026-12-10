---
name: fastapi-service
description: Build a FastAPI service with pydantic models, SQLite/Postgres and pytest.
tags: [fastapi, python, node, typescript]
---

1. Layout: app/main.py, app/models.py, app/db.py, tests/.
2. Every route has typed request/response models and a test using TestClient.
3. `uvicorn app.main:app --reload` for dev; ship a Dockerfile and README.
