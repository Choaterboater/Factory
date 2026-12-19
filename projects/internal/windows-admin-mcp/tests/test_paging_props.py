"""AC 20: property test for page() + char budget: following next_call yields every item once, in order."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from windows_admin_mcp.models import ServiceList
from windows_admin_mcp.paging import page, paged_result


def test_page_unit():
    items = list("abcdefg")
    assert page(items, 0, 3, "t", {"offset": 0, "limit": 3})[1] == "truncated"
    kept, status, nc = page(items, 6, 3, "t", {"offset": 6, "limit": 3})
    assert (kept, status, nc) == (["g"], "ok", None)
    kept, status, nc = page([], 0, 5, "t", {})
    assert (kept, status, nc) == ([], "ok", None)


def _item(i: int, pad: int) -> dict:
    return {"name": f"s{i:04d}", "display_name": "x" * pad, "state": "running", "start_type": "manual"}


@settings(max_examples=250, deadline=None)
@given(
    count=st.integers(0, 300),
    limit=st.integers(1, 200),
    budget=st.integers(500, 20000),
    pads=st.lists(st.integers(0, 400), min_size=1, max_size=10),
)
def test_c20_following_next_call_yields_everything_once(count, limit, budget, pads):
    items = [_item(i, pads[i % len(pads)]) for i in range(count)]
    args = {"name_contains": None, "offset": 0, "limit": limit}
    seen: list[str] = []
    pages = 0
    while True:
        result = paged_result(
            ServiceList, items, args["offset"], args["limit"], "list_services", args,
            budget=budget, total=count, untrusted_fields=["display_name"],
        )
        pages += 1
        assert pages <= count + 1
        assert len(result.items) <= limit
        assert len(result.model_dump_json()) <= budget or len(result.items) == 1
        seen += [i["name"] for i in result.items]
        if result.next_call is None:
            assert result.status == "ok"
            break
        assert result.status == "truncated"
        assert result.items, "a truncated page must make progress"
        assert result.next_call.tool == "list_services"
        args = result.next_call.arguments
    assert seen == [i["name"] for i in items]
