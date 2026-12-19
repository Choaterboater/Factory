"""Builds the summary: runs every source, keeps last-good values for the stale state, caches."""

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from threading import Lock
from zoneinfo import ZoneInfo

import httpx

from .baseline import BaselineStore
from .models import Summary, Tile, TileItem
from .settings import Settings
from .sources import JsonValueSource, ShortlinksSource, SourceError, ValueData

POLL_SECONDS = 30
STALE_AFTER_SECONDS = 120

LABELS = {
    "clicks_today": "Clicks today",
    "clicks_total": "Total clicks",
    "top_links": "Top links",
    "open_tasks": "Open tasks",
    "invoices_today": "Invoices today",
}
TILE_ORDER = list(LABELS)


@dataclass
class TileState:
    """The last good reading of one tile (None until a source first succeeds)."""

    value: int | float | None = None
    unit: str | None = None
    detail: str | None = None
    items: list[TileItem] = field(default_factory=list)
    updated_at: str | None = None


class Panel:
    def __init__(
        self,
        settings: Settings,
        tz: ZoneInfo,
        client: httpx.Client,
        clock: Callable[[], datetime],
    ) -> None:
        self._settings = settings
        self._tz = tz
        self._clock = clock
        self._baselines = BaselineStore(settings.db_path, tz)
        self._shortlinks = (
            ShortlinksSource(client, settings.shortlinks_api_url)
            if settings.shortlinks_api_url
            else None
        )
        self._tasks = JsonValueSource(client, settings.tasks_url) if settings.tasks_url else None
        self._invoices = (
            JsonValueSource(client, settings.invoices_url) if settings.invoices_url else None
        )
        self._last_good: dict[str, TileState] = {}
        self._lock = Lock()
        self._cached: tuple[datetime, Summary] | None = None

    def summary(self) -> Summary:
        with self._lock:
            now = self._clock()
            if self._cached is not None and self._settings.cache_seconds > 0:
                cached_at, cached = self._cached
                if (now - cached_at).total_seconds() < self._settings.cache_seconds:
                    return cached
            summary = self._build(now)
            self._cached = (now, summary)
            return summary

    def _stamp(self, now: datetime) -> str:
        return now.astimezone(self._tz).isoformat(timespec="seconds")

    def _build(self, now: datetime) -> Summary:
        stamp = self._stamp(now)
        tiles: dict[str, Tile] = {}
        tiles.update(self._shortlinks_tiles(now, stamp))
        tiles["open_tasks"] = self._value_tile("open_tasks", self._tasks, stamp)
        tiles["invoices_today"] = self._value_tile("invoices_today", self._invoices, stamp)
        return Summary(
            generated_at=stamp,
            tz=self._settings.panel_tz,
            poll_seconds=POLL_SECONDS,
            stale_after_seconds=STALE_AFTER_SECONDS,
            tiles=[tiles[key] for key in TILE_ORDER],
        )

    def _ok(self, key: str, state: TileState) -> Tile:
        self._last_good[key] = state
        return Tile(
            key=key,
            label=LABELS[key],
            value=state.value,
            unit=state.unit,
            status="ok",
            detail=state.detail,
            updated_at=state.updated_at,
            items=state.items,
        )

    def _failed(self, key: str, error: str) -> Tile:
        last = self._last_good.get(key)
        if last is None:
            return Tile(
                key=key,
                label=LABELS[key],
                value=None,
                unit=None,
                status="error",
                detail=error,
                updated_at=None,
                items=[],
            )
        return Tile(
            key=key,
            label=LABELS[key],
            value=last.value,
            unit=last.unit,
            status="stale",
            detail=error,
            updated_at=last.updated_at,
            items=last.items,
        )

    @staticmethod
    def _not_configured(key: str) -> Tile:
        return Tile(
            key=key,
            label=LABELS[key],
            value=None,
            unit=None,
            status="not_configured",
            detail=None,
            updated_at=None,
            items=[],
        )

    def _shortlinks_tiles(self, now: datetime, stamp: str) -> dict[str, Tile]:
        keys = ("clicks_today", "clicks_total", "top_links")
        if self._shortlinks is None:
            return {key: self._not_configured(key) for key in keys}
        try:
            data = self._shortlinks.fetch()
        except SourceError as exc:
            return {key: self._failed(key, f"shortlinks-api: {exc}") for key in keys}
        try:
            today = self._baselines.clicks_today(data.total, now)
            clicks_today = self._ok(
                "clicks_today", TileState(value=today.value, detail=today.detail, updated_at=stamp)
            )
        except sqlite3.Error as exc:
            clicks_today = self._failed("clicks_today", f"baseline database: {exc}")
        return {
            "clicks_today": clicks_today,
            "clicks_total": self._ok("clicks_total", TileState(value=data.total, updated_at=stamp)),
            "top_links": self._ok(
                "top_links",
                TileState(
                    items=[TileItem(label=code, value=clicks) for code, clicks in data.top],
                    updated_at=stamp,
                ),
            ),
        }

    def _value_tile(self, key: str, source: JsonValueSource | None, stamp: str) -> Tile:
        if source is None:
            return self._not_configured(key)
        try:
            data: ValueData = source.fetch()
        except SourceError as exc:
            return self._failed(key, str(exc))
        return self._ok(key, TileState(value=data.value, unit=data.unit, updated_at=stamp))
