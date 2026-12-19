"""Settings read from environment variables."""

import os
from collections.abc import Mapping
from dataclasses import dataclass
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DEFAULT_CACHE_SECONDS = 15.0


@dataclass(frozen=True)
class Settings:
    shortlinks_api_url: str | None = None
    tasks_url: str | None = None
    invoices_url: str | None = None
    panel_tz: str = "UTC"
    db_path: str = "panel.db"
    token: str | None = None
    cache_seconds: float = DEFAULT_CACHE_SECONDS

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "Settings":
        env = os.environ if env is None else env

        def opt(name: str) -> str | None:
            value = env.get(name, "").strip()
            return value or None

        cache_raw = opt("PANEL_CACHE_SECONDS")
        if cache_raw is None:
            cache_seconds = DEFAULT_CACHE_SECONDS
        else:
            try:
                cache_seconds = float(cache_raw)
            except ValueError as exc:
                raise ValueError(f"PANEL_CACHE_SECONDS must be a number, got {cache_raw!r}") from exc
            if cache_seconds < 0:
                raise ValueError("PANEL_CACHE_SECONDS must not be negative")
        return cls(
            shortlinks_api_url=opt("SHORTLINKS_API_URL"),
            tasks_url=opt("TASKS_URL"),
            invoices_url=opt("INVOICES_URL"),
            panel_tz=opt("PANEL_TZ") or "UTC",
            db_path=opt("PANEL_DB_PATH") or "panel.db",
            token=opt("PANEL_TOKEN"),
            cache_seconds=cache_seconds,
        )

    def zone(self) -> ZoneInfo:
        """Return the configured time zone, or raise ValueError naming PANEL_TZ."""
        try:
            return ZoneInfo(self.panel_tz)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError(
                f"PANEL_TZ={self.panel_tz!r} is not a known IANA time zone name"
            ) from exc
