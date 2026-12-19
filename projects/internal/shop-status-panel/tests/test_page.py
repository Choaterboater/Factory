"""The panel page: served, ES5-safe, self-contained (AC 20-24)."""

import re
from pathlib import Path

import pytest

import shop_status_panel

PAGE = Path(shop_status_panel.__file__).parent / "static" / "panel.html"
KEYS = ["clicks_today", "clicks_total", "top_links", "open_tasks", "invoices_today"]


@pytest.fixture
def html(make_client) -> str:
    response = make_client(token="s3cret").get("/")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    return response.text


def scripts(html: str) -> list[str]:
    return re.findall(r"<script[^>]*>(.*?)</script>", html, flags=re.S)


def test_serves_the_static_file(html):
    assert html == PAGE.read_text(encoding="utf-8")


def test_script_is_es5(html):
    assert 'type="module"' not in html
    bodies = scripts(html)
    assert bodies and all(body.strip() for body in bodies)
    for body in bodies:
        for banned in [
            "import ", "export ", "=>", "let ", "const ", "`", "async ", "await ",
            "?.", "??", "globalThis", "class ",
        ]:
            assert banned not in body, banned


def test_self_contained(html):
    assert not re.search(r"""(src|href)\s*=\s*["']?(https?:)?//""", html)
    assert '<link rel="stylesheet"' not in html
    assert "<script src" not in html


def test_required_behaviour_hooks(html):
    for needle in [
        "/api/summary", "visibilitychange", "online", "wakeLock", "localStorage",
        "XMLHttpRequest", '<meta name="viewport"', 'id="age"', 'id="banner"',
        "X-Panel-Token", "location.reload",
    ]:
        assert needle in html, needle
    for key in KEYS:
        assert f'id="tile-{key}"' in html


def test_orientation_layout(html):
    assert "@media (orientation: portrait)" in html
    assert "@media (orientation: landscape)" in html
