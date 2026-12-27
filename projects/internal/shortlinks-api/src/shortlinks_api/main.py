"""HTTP entry point for shortlinks-api (internal)."""

import json
import math
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from threading import Lock
from typing import Annotated, Final

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse

from . import __version__
from .hostguard import HostGuardMiddleware
from .models import RESERVED_CODES, Health, Link, LinkCreate, LinkRecord
from .store import CodeTakenError, LinkRepository

DEFAULT_DB_PATH = "shortlinks.db"
# The HTTP/1.1 parser we ship and test against (uvicorn --http httptools). h11 accepts bare LF,
# obs-fold and Content-Length with Transfer-Encoding on a kept-alive connection; see test_wire.py.
HTTP_PARSER: Final = "httptools"
NOT_FOUND = {404: {"description": "Link not found"}}
# SQLite INTEGER is a signed 64-bit value; larger offsets would overflow in the driver.
MAX_OFFSET = 2**63 - 1


class AsciiJSONResponse(JSONResponse):
    """JSON response that escapes non-ASCII characters.

    A lone UTF-16 surrogate in a request body (a JSON escape such as backslash-u-d800) is echoed
    back as the ``input`` of a validation error. It cannot be encoded as UTF-8, so the default
    renderer raised and the client got a 500. With ``ensure_ascii`` it is written as an escape.
    """

    def render(self, content: object) -> bytes:
        return json.dumps(
            content, ensure_ascii=True, allow_nan=False, separators=(",", ":")
        ).encode("ascii")


def finite_json(value: object) -> object:
    """Replace non-finite floats with their string form so the value is valid JSON.

    Python's JSON parser accepts the non-standard ``NaN``/``Infinity`` tokens and parses
    overflowing numbers such as ``1e999`` as ``inf``. A validation error echoes that value back
    as ``input``, and rendering it with ``allow_nan=False`` raised, turning a 422 into a 500.
    """
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    if isinstance(value, dict):
        return {key: finite_json(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [finite_json(item) for item in value]
    return value


async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    return AsciiJSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        content={"detail": finite_json(jsonable_encoder(exc.errors()))},
    )


def short_url_for(code: str, request: Request, base_url: str | None) -> str:
    base = base_url or str(request.base_url)
    return f"{base.rstrip('/')}/{code}"


def create_app(db_path: str | None = None, base_url: str | None = None) -> FastAPI:
    """Build the app. Settings default to SHORTLINKS_DB_PATH / SHORTLINKS_BASE_URL."""
    resolved_db = db_path or os.environ.get("SHORTLINKS_DB_PATH") or DEFAULT_DB_PATH
    resolved_base = base_url or os.environ.get("SHORTLINKS_BASE_URL") or None

    repo_lock = Lock()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.repo = LinkRepository(resolved_db)
        try:
            yield
        finally:
            app.state.repo.close()
            app.state.repo = None

    app = FastAPI(
        title="shortlinks-api",
        description="REST API for a URL shortener: create short links, redirect, "
        "and per-link click counts, stored in SQLite",
        version=__version__,
        lifespan=lifespan,
    )
    app.add_exception_handler(RequestValidationError, validation_error_handler)  # type: ignore[arg-type]
    app.add_middleware(HostGuardMiddleware)

    def get_repo(request: Request) -> LinkRepository:
        # The lifespan normally creates the repository; fall back to creating it lazily so the
        # app still works when the lifespan did not run (e.g. TestClient used without `with`).
        state = request.app.state
        if getattr(state, "repo", None) is None:
            with repo_lock:
                if getattr(state, "repo", None) is None:
                    state.repo = LinkRepository(resolved_db)
        return state.repo

    Repo = Annotated[LinkRepository, Depends(get_repo)]

    def to_link(record: LinkRecord, request: Request) -> Link:
        return Link(**record.model_dump(), short_url=short_url_for(record.code, request, resolved_base))

    @app.get("/health", response_model=Health, tags=["meta"])
    def health() -> Health:
        return Health(status="ok", version=__version__)

    # Explicit HEAD so uptime checkers probing with HEAD are not caught by HEAD /{code} (404).
    @app.head("/health", response_model=Health, tags=["meta"])
    def health_head() -> Health:
        return Health(status="ok", version=__version__)

    @app.post(
        "/links",
        response_model=Link,
        status_code=status.HTTP_201_CREATED,
        responses={409: {"description": "Custom code already in use"}},
        tags=["links"],
    )
    def create_link(payload: LinkCreate, request: Request, repo: Repo) -> Link:
        try:
            record = repo.create(payload.url, payload.code)
        except CodeTakenError as exc:
            raise HTTPException(status_code=409, detail=f"code '{exc}' is already in use") from exc
        return to_link(record, request)

    @app.get("/links", response_model=list[Link], tags=["links"])
    def list_links(
        request: Request,
        repo: Repo,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
        offset: Annotated[int, Query(ge=0, le=MAX_OFFSET)] = 0,
    ) -> list[Link]:
        return [to_link(record, request) for record in repo.list(limit, offset)]

    @app.get("/links/{code}", response_model=Link, responses=NOT_FOUND, tags=["links"])
    def get_link(code: str, request: Request, repo: Repo) -> Link:
        record = repo.get(code)
        if record is None:
            raise HTTPException(status_code=404, detail="link not found")
        return to_link(record, request)

    @app.delete(
        "/links/{code}",
        status_code=status.HTTP_204_NO_CONTENT,
        response_class=Response,
        responses=NOT_FOUND,
        tags=["links"],
    )
    def delete_link(code: str, repo: Repo) -> Response:
        if not repo.delete(code):
            raise HTTPException(status_code=404, detail="link not found")
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    # Catch-all redirects: declared last so they never shadow the routes above.
    redirect_route = {
        "status_code": status.HTTP_302_FOUND,
        "response_class": RedirectResponse,
        "responses": {302: {"description": "Redirect to the target URL"}, **NOT_FOUND},
        "tags": ["redirect"],
    }

    def allowed_methods(path: str) -> str:
        methods = {
            method
            for route in app.routes
            if getattr(route, "path", None) == path
            for method in getattr(route, "methods", None) or ()
        }
        return ", ".join(sorted(methods))

    def redirect_to(url: str | None) -> RedirectResponse:
        if url is None:
            raise HTTPException(status_code=404, detail="link not found")
        return RedirectResponse(url, status_code=status.HTTP_302_FOUND)

    @app.get("/{code}", **redirect_route)
    def follow_link(code: str, repo: Repo) -> RedirectResponse:
        return redirect_to(repo.record_click(code))

    @app.head("/{code}", **redirect_route)
    def head_link(code: str, repo: Repo) -> RedirectResponse:
        """Same redirect as GET, for link checkers and unfurlers; does not count a click."""
        if code in RESERVED_CODES:
            # A fixed route (e.g. /links) owns this path but has no HEAD handler: 405, not 404.
            raise HTTPException(
                status_code=status.HTTP_405_METHOD_NOT_ALLOWED,
                detail="Method Not Allowed",
                headers={"Allow": allowed_methods(f"/{code}")},
            )
        record = repo.get(code)
        return redirect_to(record.url if record is not None else None)

    return app


app = create_app()
