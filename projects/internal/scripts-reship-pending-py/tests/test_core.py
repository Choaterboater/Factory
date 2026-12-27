from scripts_reship_pending_py.core import (
    AUTH_FAILURE_MARKERS,
    format_table,
    make_row,
    parse_ship_result,
    plan_builds,
    summarise,
)


def test_plan_builds_newest_per_branch():
    planned, superseded = plan_builds([(5, "a"), (3, "a"), (9, "a"), (4, "b")])
    assert planned == [(4, "b"), (9, "a")]
    assert [(r["build"], r["detail"]) for r in superseded] == [
        (3, "superseded by #9"), (5, "superseded by #9")]
    assert all(r["status"] == "superseded" and r["ahead"] is None for r in superseded)


def test_parse_ship_result_success_takes_first_url():
    status, url, detail, auth = parse_ship_result(
        0, "build #7: pass https://github.com/o/r/pull/7\n", "")
    assert (status, url, detail, auth) == (
        "shipped", "https://github.com/o/r/pull/7", "https://github.com/o/r/pull/7", False)


def test_parse_ship_result_auth_failure():
    out = "build #6: unshipped pr create failed: HTTP 401: Requires authentication (x)\n"
    status, url, detail, auth = parse_ship_result(1, out, "")
    assert status == "failed" and url is None and auth is True
    assert detail == out.strip()
    assert "HTTP 401" in AUTH_FAILURE_MARKERS


def test_parse_ship_result_other_failure_uses_last_line():
    status, _, detail, auth = parse_ship_result(1, "build #401: unshipped\n", "boom\n\n")
    assert (status, detail, auth) == ("failed", "boom", False)


def test_summarise_and_table_dry_run():
    rows = [make_row(2, "b", "would_ship", "would ship", 1),
            make_row(1, "a", "superseded", "superseded by #2")]
    assert summarise(rows)["would_ship"] == 1
    text = format_table(rows, dry_run=True).splitlines()
    assert text[1].startswith("#1") and text[2].startswith("#2")
    assert text[-1] == "would ship 1, skipped 0, failed 0, superseded 1"
