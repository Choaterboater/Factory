"""Tasks and invoices JSON sources (AC 17-18)."""

import httpx
import pytest

from .conftest import INVOICES, TASKS, tiles


def test_tasks_and_invoices_ok(make_client, upstream):
    upstream.value(TASKS, {"value": 7})
    upstream.value(INVOICES, {"value": 1250.5, "unit": "EUR"})
    t = tiles(make_client(tasks_url=TASKS, invoices_url=INVOICES).get("/api/summary"))
    assert (t["open_tasks"]["status"], t["open_tasks"]["value"], t["open_tasks"]["unit"]) == (
        "ok", 7, None,
    )
    assert isinstance(t["open_tasks"]["value"], int)
    assert (t["invoices_today"]["status"], t["invoices_today"]["value"]) == ("ok", 1250.5)
    assert t["invoices_today"]["unit"] == "EUR"


def _timeout(request: httpx.Request) -> httpx.Response:
    raise httpx.ReadTimeout("slow", request=request)


BAD = {
    "http404": lambda _r: httpx.Response(404),
    "not_json": lambda _r: httpx.Response(200, text="<html>oops</html>"),
    "missing_value": lambda _r: httpx.Response(200, json={"count": 3}),
    "not_object": lambda _r: httpx.Response(200, json=[7]),
    "string": lambda _r: httpx.Response(200, json={"value": "7"}),
    "bool": lambda _r: httpx.Response(200, json={"value": True}),
    "null": lambda _r: httpx.Response(200, json={"value": None}),
    "nan": lambda _r: httpx.Response(200, content=b'{"value": NaN}'),
    "infinity": lambda _r: httpx.Response(200, content=b'{"value": Infinity}'),
    "bad_unit": lambda _r: httpx.Response(200, json={"value": 1, "unit": 5}),
    "timeout": _timeout,
}


@pytest.mark.parametrize("case", list(BAD))
@pytest.mark.parametrize("key,url,setting", [
    ("open_tasks", TASKS, "tasks_url"),
    ("invoices_today", INVOICES, "invoices_url"),
])
def test_bad_upstream_is_error(make_client, upstream, case, key, url, setting):
    upstream.on(url, BAD[case])
    tile = tiles(make_client(**{setting: url}).get("/api/summary"))[key]
    assert tile["status"] == "error"
    assert tile["value"] is None
    assert tile["detail"]


def test_timeout_detail(make_client, upstream):
    upstream.on(TASKS, _timeout)
    assert tiles(make_client(tasks_url=TASKS).get("/api/summary"))["open_tasks"]["detail"] == "timed out"
