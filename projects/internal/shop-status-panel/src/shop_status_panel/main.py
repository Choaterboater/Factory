"""HTTP entry point for shop-status-panel (internal)."""

import secrets
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Query, status
from fastapi.responses import HTMLResponse

from . import __version__
from .models import Health, Summary
from .panel import Panel
from .settings import Settings

PAGE_PATH = Path(__file__).parent / "static" / "panel.html"


def _utc_now() -> datetime:
    return datetime.now(UTC)


def create_app(
    settings: Settings | None = None,
    *,
    transport: httpx.BaseTransport | None = None,
    clock: Callable[[], datetime] | None = None,
) -> FastAPI:
    settings = Settings.from_env() if settings is None else settings
    tz = settings.zone()
    client = httpx.Client(transport=transport, follow_redirects=False)
    panel = Panel(settings, tz, client, clock or _utc_now)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        client.close()

    app = FastAPI(
        title="shop-status-panel",
        description="Desk status panel for a spare phone: shortlink clicks, open tasks, invoices.",
        version=__version__,
        lifespan=lifespan,
    )
    app.state.panel = panel

    def require_token(
        token: Annotated[str | None, Query()] = None,
        x_panel_token: Annotated[str | None, Header()] = None,
    ) -> None:
        if settings.token is None:
            return
        given = x_panel_token or token or ""
        if not secrets.compare_digest(given.encode(), settings.token.encode()):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="bad or missing token")

    @app.get("/health", response_model=Health)
    def health() -> Health:
        return Health(status="ok", version=__version__)

    @app.get(
        "/api/summary",
        response_model=Summary,
        dependencies=[Depends(require_token)],
        responses={401: {"description": "PANEL_TOKEN is set and the token is missing or wrong"}},
    )
    def summary() -> Summary:
        return panel.summary()

    @app.get("/", response_class=HTMLResponse)
    def page() -> HTMLResponse:
        return HTMLResponse(PAGE_PATH.read_text(encoding="utf-8"))

    return app


app = create_app()
