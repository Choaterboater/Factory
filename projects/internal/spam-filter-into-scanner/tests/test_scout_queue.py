"""AC 16-18: Scout's trending queue skips spam, rows outside the daily window and repos already filed."""

import datetime as dt

import pytest

from conftest import EXPECTED
from factory import agents, daemon, research, state

TODAY = dt.date(2026, 12, 12)
SKIPPED = {"anomalyco/blood", *(n for n in EXPECTED if "GTA6-Vice-City" in n)}


@pytest.fixture
def scout(sample, monkeypatch):
    agents.seed()
    conn = state.open_db()
    monkeypatch.setattr(research, "collect", lambda topic, out, **k: None)
    monkeypatch.setattr(daemon.scanner, "load", lambda: sample)

    def run():
        before = {i["id"] for i in state.list_ideas(conn)}
        daemon.scout_job(conn, agents.find_agent("scout"), scan=lambda: None, today=TODAY)
        return [i for i in state.list_ideas(conn) if i["id"] not in before and i["source"] == "trending"]

    run.conn = conn
    yield run
    conn.close()


def _skip_events(conn):
    return [e["message"] for e in state.events(conn) if e["message"].startswith("Scout skipped")]


def test_queue_files_only_clean_fresh_rows(scout, sample):
    filed = scout()
    assert {daemon._meta(i)["repo"] for i in filed} == {"huami1314/Facet"}
    (msg,) = _skip_events(scout.conn)
    assert msg.startswith("Scout skipped 5 spam-flagged repo(s): ")
    assert {item.split(" (")[0] for item in msg.split(": ", 1)[1].split("; ")} == SKIPPED


def test_blood_without_size_is_filed(scout, sample):
    del sample["anomalyco/blood"]["size_kb"]
    filed = scout()
    assert {daemon._meta(i)["repo"] for i in filed} == {"huami1314/Facet", "anomalyco/blood"}
    (msg,) = _skip_events(scout.conn)
    assert msg.startswith("Scout skipped 4 spam-flagged repo(s): ")


def test_meta_has_url_and_score(scout, sample):
    (idea,) = scout()
    meta = daemon._meta(idea)
    assert meta["url"] and meta["url"] == sample["huami1314/Facet"]["url"]
    assert (meta["spam_score"], meta["spam_reasons"]) == (0, [])
    assert meta["repo"] == "huami1314/Facet"


def test_dedupe_by_repo_any_status(scout):
    iid = state.add_idea(scout.conn, "Something else about Facet", source="trending", repo="huami1314/Facet")
    state.update_idea(scout.conn, iid, status="dismissed")
    assert scout() == []


def test_second_run_same_day_files_nothing(scout):
    assert len(scout()) == 1
    assert scout() == []

