import copy
import json
from pathlib import Path

import pytest

from registry_audit.core import audit, format_text

FIXTURES = Path(__file__).parent / "fixtures"
SNAPSHOT = FIXTURES / "registry_2026-12-25.json"
SAMPLE = FIXTURES / "registry_sample.json"


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def snapshot_report() -> dict:
    return audit(load(SNAPSHOT))


def test_snapshot_summary(snapshot_report):
    r = snapshot_report
    assert r["summary"] == {
        "groups": 17, "repos": 61, "farm": 12, "transfer": 3, "rename": 1, "burst": 1, "duplicates": 4,
    }
    assert (r["rows"], r["skipped"], r["gap_s"]) == (691, 0, 5)


def test_snapshot_duplicates(snapshot_report):
    got = {(d["kind"], d["keep"], d["drop"]) for d in snapshot_report["duplicates"]}
    assert got == {
        ("transfer", "nvdriver/nvdriver", "QuixiAI/nvdriver"),
        ("rename", "wrong-nebula/sculta", "wrong-nebula/forma"),
        ("transfer", "larpcity/larp", "gamingwithhomie/larp"),
        ("transfer", "adaptyteam/paywall-expert", "ABurakk/paywall-expert"),
    }
    for d in snapshot_report["duplicates"]:
        assert d["reasons"][0] == "same-created-second"
        expected = "same-name-different-owner" if d["kind"] == "transfer" else "same-owner-different-name"
        assert d["reasons"][1] == expected


def test_snapshot_named_groups(snapshot_report):
    groups = snapshot_report["groups"]
    bursts = [g for g in groups if g["kind"] == "burst"]
    assert len(bursts) == 1
    assert bursts[0]["repos"] == ["xuejiy666-ai/assetcrypt", "xuejiy666-ai/xuejiyvm"]
    assert "same-owner-burst" in bursts[0]["reasons"]
    assert bursts[0]["confidence"] is None

    wave = next(g for g in groups if g["start"] == "2026-12-04T00:15:49Z")
    assert (wave["kind"], wave["size"], wave["span_s"], wave["confidence"]) == ("farm", 13, 22, "strong")

    flux = next(g for g in groups if "TileAreaNurture/Flux-Local-Ai" in g["repos"])
    assert (flux["kind"], flux["size"], flux["span_s"]) == ("farm", 3, 6)

    pair = next(g for g in groups if g["repos"] == ["narirysu1971/tallyforge", "specenlahi1972/clearspan"])
    assert (pair["kind"], pair["confidence"]) == ("farm", "weak")
    assert pair["reasons"] == ["created-within-5s", "distinct-owners:2", "distinct-names:2"]


def test_snapshot_ordering(snapshot_report):
    starts = [g["start"] for g in snapshot_report["groups"]]
    assert starts == sorted(starts)
    enhanced = next(g for g in snapshot_report["groups"] if g["size"] == 9)
    assert enhanced["repos"][0] == "AmberVendorRuminate/btcrecover-Enhanced"
    assert (enhanced["owners"], enhanced["names"]) == (9, 9)


@pytest.mark.parametrize("gap,groups,repos", [(0, 16, 34), (5, 17, 61), (10, 20, 72)])
def test_gap_values(gap, groups, repos):
    s = audit(load(SNAPSHOT), gap_s=gap)["summary"]
    assert (s["groups"], s["repos"]) == (groups, repos)


def test_sample_summary_and_innocent_pair():
    r = audit(load(SAMPLE))
    assert r["rows"] == 20
    assert r["summary"] == {
        "groups": 5, "repos": 18, "farm": 2, "transfer": 1, "rename": 1, "burst": 1, "duplicates": 2,
    }
    flat = json.dumps({"groups": r["groups"], "duplicates": r["duplicates"]})
    assert "teee000/Roll-JEPA" not in flat
    assert "Valen-Team/open-skydive" not in flat


def test_audit_does_not_mutate_input():
    reg = load(SAMPLE)
    before = copy.deepcopy(reg)
    audit(reg)
    assert reg == before


def test_skipped_rows_counted():
    reg = {
        "a/no-created": {"first_seen": "2026-12-01T00:00:00+00:00"},
        "a/bad-created": {"created_at": "yesterday"},
        "noslash": {"created_at": "2026-12-01T00:00:00Z"},
        "a/not-a-dict": ["2026-12-01T00:00:00Z"],
        "x/one": {"created_at": "2026-12-01T00:00:00Z"},
        "y/two": {"created_at": "2026-12-01T00:00:01Z"},
    }
    r = audit(reg)
    assert (r["skipped"], r["rows"]) == (4, 6)
    assert r["groups"][0]["repos"] == ["x/one", "y/two"]


def test_keep_drop_tiebreaks():
    t = "2026-12-01T00:00:00Z"
    # same first_seen -> later last_seen wins
    reg = {
        "old/proj": {"created_at": t, "first_seen": "2026-12-02T00:00:00+00:00", "last_seen": "2026-12-05T00:00:00+00:00"},
        "new/proj": {"created_at": t, "first_seen": "2026-12-02T00:00:00+00:00", "last_seen": "2026-12-03T00:00:00+00:00"},
    }
    d = audit(reg)["duplicates"][0]
    assert (d["kind"], d["keep"], d["drop"]) == ("transfer", "old/proj", "new/proj")
    # missing seen fields sort earliest; full tie -> key sorting last wins
    reg = {"o/alpha": {"created_at": t}, "o/beta": {"created_at": t}}
    d = audit(reg)["duplicates"][0]
    assert (d["kind"], d["keep"], d["drop"]) == ("rename", "o/beta", "o/alpha")
    reg = {"o/alpha": {"created_at": t, "first_seen": "2026-12-02T00:00:00+00:00"}, "o/beta": {"created_at": t}}
    assert audit(reg)["duplicates"][0]["keep"] == "o/alpha"


def test_case_insensitive_transfer_and_singletons_ignored():
    reg = {
        "Alice/Tool": {"created_at": "2026-12-01T00:00:00Z"},
        "bob/tool": {"created_at": "2026-12-01T00:00:00Z"},
        "lonely/repo": {"created_at": "2026-12-01T03:00:00Z"},
    }
    r = audit(reg)
    assert r["summary"]["groups"] == 1
    assert r["groups"][0]["kind"] == "transfer"
    assert r["groups"][0]["names"] == 1


def test_negative_gap_rejected():
    with pytest.raises(ValueError):
        audit({}, gap_s=-1)


def test_format_text_header_and_lines(snapshot_report):
    lines = format_text(snapshot_report).splitlines()
    assert lines[0] == "17 groups / 61 repos: 12 farm, 3 transfer, 1 rename, 1 burst"
    assert len(lines) == 1 + 17 + 4
    assert lines[-1].startswith("transfer: keep adaptyteam/paywall-expert, drop ABurakk/paywall-expert")
