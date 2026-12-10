"""Request and response models for shortlinks-api."""

import re
from urllib.parse import quote, urlsplit, urlunsplit

from pydantic import AnyHttpUrl, BaseModel, Field, TypeAdapter, ValidationError, field_validator

MAX_URL_LENGTH = 2048
CODE_PATTERN = re.compile(r"^[A-Za-z0-9_-]{3,32}$")
RESERVED_CODES = frozenset({"links", "health", "docs", "redoc", "openapi.json"})

_http_url = TypeAdapter(AnyHttpUrl)

# Characters Starlette's RedirectResponse leaves unescaped in the Location header (plus the
# always-safe unreserved set). Storing URLs pre-quoted with this set makes the stored URL and
# the Location header identical.
_LOCATION_SAFE = ":/%#?=@[]!$&'()*+,;"


def _has_control_chars(value: str) -> bool:
    return any(ord(c) < 0x20 or 0x7F <= ord(c) < 0xA0 for c in value)


def normalize_url(value: str) -> str:
    """Validate an http(s) URL and return the exact form used as the redirect Location.

    Non-ASCII hosts become punycode (IDNA), and any remaining non-ASCII or unsafe characters
    are percent-encoded the same way the redirect response would encode them.
    """
    value = value.strip()
    if _has_control_chars(value):
        raise ValueError("url must not contain control characters")
    # Pydantic (WHATWG rules) treats a backslash as "/" and repairs "https:host", but we store the raw
    # string, so such URLs would redirect somewhere other than what was validated. Reject them.
    if "\\" in value:
        raise ValueError("url must not contain backslashes")
    if not urlsplit(value).netloc:
        raise ValueError("url must be an absolute http or https URL with a host")
    try:
        parsed = _http_url.validate_python(value)
    except ValidationError as exc:
        raise ValueError("url must be a valid http or https URL") from exc
    parts = urlsplit(value)
    if not parts.netloc.isascii():
        userinfo, at, hostport = parts.netloc.rpartition("@")
        port = f":{parts.port}" if parts.port is not None else ""
        netloc = f"{quote(userinfo, safe=_LOCATION_SAFE)}{at}{parsed.host}{port}"
        parts = parts._replace(netloc=netloc)
        value = urlunsplit(parts)
    return quote(value, safe=_LOCATION_SAFE)


class LinkCreate(BaseModel):
    """Payload for creating a short link."""

    url: str = Field(
        max_length=MAX_URL_LENGTH,
        description="Target http(s) URL, at most 2048 characters.",
        examples=["https://example.com/some/long/path"],
    )
    code: str | None = Field(
        default=None,
        description="Optional custom slug: 3-32 chars of A-Z, a-z, 0-9, '_' or '-'.",
        examples=["docs-home"],
    )

    @field_validator("url")
    @classmethod
    def _check_url(cls, value: str) -> str:
        normalized = normalize_url(value)
        if len(normalized) > MAX_URL_LENGTH:
            raise ValueError(f"url must be at most {MAX_URL_LENGTH} characters once encoded")
        return normalized

    @field_validator("code")
    @classmethod
    def _check_code(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not CODE_PATTERN.fullmatch(value):
            raise ValueError("code must be 3-32 characters of A-Z, a-z, 0-9, '_' or '-'")
        if value.lower() in RESERVED_CODES:
            raise ValueError(f"code '{value}' is reserved")
        return value


class LinkRecord(BaseModel):
    """A link as stored in the database."""

    code: str
    url: str
    clicks: int
    created_at: str
    last_clicked_at: str | None


class Link(LinkRecord):
    """A link as returned by the API."""

    short_url: str


class Health(BaseModel):
    status: str
    version: str
