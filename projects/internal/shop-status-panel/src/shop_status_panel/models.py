"""Response models: the fixed /api/summary contract."""

from typing import Literal

from pydantic import BaseModel

TileStatus = Literal["ok", "stale", "error", "not_configured"]
TileKey = Literal["clicks_today", "clicks_total", "top_links", "open_tasks", "invoices_today"]


class TileItem(BaseModel):
    label: str
    value: int | float


class Tile(BaseModel):
    key: TileKey
    label: str
    value: int | float | None
    unit: str | None
    status: TileStatus
    detail: str | None
    updated_at: str | None
    items: list[TileItem]


class Summary(BaseModel):
    generated_at: str
    tz: str
    poll_seconds: int
    stale_after_seconds: int
    tiles: list[Tile]


class Health(BaseModel):
    status: str
    version: str
