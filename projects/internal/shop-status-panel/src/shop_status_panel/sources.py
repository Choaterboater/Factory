"""Upstream data sources. Each fetch either returns clean data or raises SourceError."""

import math
from dataclasses import dataclass, field

import httpx

PAGE_SIZE = 100
MAX_PAGES = 1000
TOP_LINKS = 3
JSON_TIMEOUT_SECONDS = 5.0


class SourceError(Exception):
    """A source could not produce a trustworthy value; the message is shown on the panel."""


@dataclass(frozen=True)
class ShortlinksData:
    total: int
    top: list[tuple[str, int]] = field(default_factory=list)


@dataclass(frozen=True)
class ValueData:
    value: int | float
    unit: str | None = None


def _describe_http_error(exc: httpx.HTTPError) -> str:
    if isinstance(exc, httpx.TimeoutException):
        return "timed out"
    if isinstance(exc, httpx.ConnectError):
        return "cannot connect"
    return f"request failed ({type(exc).__name__})"


def _get_json(client: httpx.Client, url: str, params: dict[str, int] | None = None) -> object:
    try:
        response = client.get(url, params=params, timeout=JSON_TIMEOUT_SECONDS)
    except httpx.HTTPError as exc:
        raise SourceError(_describe_http_error(exc)) from exc
    if response.status_code != 200:
        raise SourceError(f"HTTP {response.status_code}")
    try:
        return response.json()
    except ValueError as exc:
        raise SourceError("response is not JSON") from exc


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def top_links(clicks_by_code: dict[str, int], limit: int = TOP_LINKS) -> list[tuple[str, int]]:
    """Most-clicked links first, ties by code ascending, links with 0 clicks left out."""
    clicked = [(code, clicks) for code, clicks in clicks_by_code.items() if clicks > 0]
    clicked.sort(key=lambda pair: (-pair[1], pair[0]))
    return clicked[:limit]


class ShortlinksSource:
    """Pages through shortlinks-api `GET /links` and sums the clicks."""

    def __init__(self, client: httpx.Client, base_url: str, max_pages: int = MAX_PAGES) -> None:
        self._client = client
        self._url = base_url.rstrip("/") + "/links"
        self._max_pages = max_pages

    def fetch(self) -> ShortlinksData:
        clicks_by_code: dict[str, int] = {}
        for page in range(self._max_pages):
            body = _get_json(
                self._client, self._url, params={"limit": PAGE_SIZE, "offset": page * PAGE_SIZE}
            )
            if not isinstance(body, list):
                raise SourceError("shortlinks-api returned an unexpected shape (expected a list)")
            for link in body:
                if not isinstance(link, dict):
                    raise SourceError("shortlinks-api returned a link that is not an object")
                code, clicks = link.get("code"), link.get("clicks")
                if not isinstance(code, str) or not _is_int(clicks) or clicks < 0:
                    raise SourceError("shortlinks-api returned a link without a valid code/clicks")
                # A link created while paging shifts later pages by one: count each code once.
                clicks_by_code[code] = clicks
            if len(body) < PAGE_SIZE:
                return ShortlinksData(
                    total=sum(clicks_by_code.values()), top=top_links(clicks_by_code)
                )
        raise SourceError(f"gave up after the page limit of {self._max_pages} pages")


def parse_value_body(body: object) -> ValueData:
    """Validate a `{"value": <number>, "unit": <str|null>?}` document strictly."""
    if not isinstance(body, dict):
        raise SourceError('expected a JSON object like {"value": 7}')
    if "value" not in body:
        raise SourceError('missing "value"')
    value = body["value"]
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise SourceError('"value" is not a number')
    if isinstance(value, float) and not math.isfinite(value):
        raise SourceError('"value" is not a finite number')
    unit = body.get("unit")
    if unit is not None and not isinstance(unit, str):
        raise SourceError('"unit" is not a string')
    return ValueData(value=value, unit=unit or None)


class JsonValueSource:
    """Reads one number from a generic JSON URL (open tasks, today's invoices)."""

    def __init__(self, client: httpx.Client, url: str) -> None:
        self._client = client
        self._url = url

    def fetch(self) -> ValueData:
        return parse_value_body(_get_json(self._client, self._url))
