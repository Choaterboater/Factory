"""Release 2 acceptance and unit tests: the equal-stars ``star-pack`` check (SPEC AC 3-13)."""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

import pytest

from registry_audit.cli import main
from registry_audit.core import audit, format_star_packs, format_text, star_packs

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "tests" / "fixtures"
FIX26 = FIX / "registry_2026-12-26.json"
FIX25 = FIX / "registry_2026-12-25.json"
SAMPLE = FIX / "registry_sample.json"
FIX26_SHA = "fb4ef1705739b5be1943faf76430faad5001f20672640bdd2fa92466b7efd5bd"

PACK_133_1226 = [
    "Abhinav00163/slack-daleven", "Drakenzxi/camtasia-dakamir", "Enzoboq/mathcad-prime",
    "abiboss/fabfilter-saturn-2", "budimaru/xy-plorer-manager", "essamalaa5500-hue/aida64-extreme",
    "janezek1234/nicelabel-cedelen", "josuepastran080-ux/directory-opus-full",
    "marcoelinsaclemente-cyber/total-commander-x64-custom", "montalesdennis877-cmd/wonder-share-full",
    "nithishvsbec2023-a11y/3ds-max-mavelin", "oluwaphonez/filmora", "traxprahzz/nolly-x-noralin",
]
EXPECTED_TUPLES = [
    ("2026-12-21", 256, 26, 26, "strong"),
    ("2026-12-07", 112, 14, 14, "strong"),
    ("2026-12-19", 133, 14, 14, "strong"),
    ("2026-12-26", 133, 13, 13, "strong"),
    ("2026-12-09", 1, 12, 4, "weak"),
    ("2026-12-06", 112, 8, 8, "strong"),
    ("2026-12-04", 209, 5, 5, "strong"),
    ("2026-12-09", 6, 5, 4, "strong"),
    ("2026-12-23", 513, 5, 5, "strong"),
]


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _run(capsys, *argv: str) -> tuple[int, str, str]:
    code = main(list(argv))
    out, err = capsys.readouterr()
    return code, out, err


def _json(capsys, *argv: str) -> dict:
    code, out, err = _run(capsys, *argv, "--json")
    assert code == 0, err
    return json.loads(out)


def _row(day: str = "2026-12-26", stars: int = 133, size_mb=0, **extra) -> dict:
    row = {
        "first_seen": f"{day}T07:00:00+00:00",
        "stars": stars,
        "size_mb": size_mb,
        "created_at": f"{day}T01:00:00Z",
    }
    row.update(extra)
    return row


def _reg(n: int, **kw) -> dict:
    return {f"owner{i}/repo{i}": _row(**kw) for i in range(n)}


# AC2 (fixture integrity)
def test_fixture26_hash_and_rows():
    assert hashlib.sha256(FIX26.read_bytes()).hexdigest() == FIX26_SHA
    assert len(_load(FIX26)) == 719


# AC3
def test_ac3_fix26_summary(capsys):
    sp = _json(capsys, "check", str(FIX26))["star_packs"]
    assert sp["summary"] == {"groups": 9, "repos": 102, "strong": 8, "weak": 1}
    assert (sp["min_group"], sp["skipped"], sp["rows"]) == (5, 0, 719)


# AC4
def test_ac4_group_order_and_confidence(capsys):
    groups = _json(capsys, "check", str(FIX26))["star_packs"]["groups"]
    got = [(g["first_seen"], g["stars"], g["size"], g["small"], g["confidence"]) for g in groups]
    assert got == EXPECTED_TUPLES
    assert list(groups[0]) == ["kind", "first_seen", "stars", "size", "small", "owners",
                               "confidence", "repos", "reasons"]
    assert all(g["kind"] == "star-pack" for g in groups)


# AC5
def test_ac5_133_group_members(capsys):
    groups = _json(capsys, "check", str(FIX26))["star_packs"]["groups"]
    g = next(g for g in groups if (g["first_seen"], g["stars"]) == ("2026-12-26", 133))
    assert g["repos"] == PACK_133_1226
    assert g["owners"] == 13
    assert g["reasons"] == ["same-first-seen-day", "stars:133", "size<=1mb:13/13"]


# AC6
def test_ac6_blind_spot_of_5s_check(capsys):
    r = _json(capsys, "check", str(FIX26))
    in_5s = {k for g in r["groups"] for k in g["repos"]}
    assert not in_5s & set(PACK_133_1226)
    packed = [k for g in r["star_packs"]["groups"] for k in g["repos"]]
    assert len(packed) == 102
    assert sum(k in in_5s for k in packed) == 15


# AC7
def test_ac7_5s_check_unchanged(capsys):
    r = _json(capsys, "check", str(FIX26))
    assert r["summary"] == {"groups": 17, "repos": 61, "farm": 12, "transfer": 3, "rename": 1,
                            "burst": 1, "duplicates": 4}
    code, out, _ = _run(capsys, "check", str(FIX26))
    lines = out.splitlines()
    assert code == 0
    assert lines[0] == "17 groups / 61 repos: 12 farm, 3 transfer, 1 rename, 1 burst"
    assert lines[:22] == format_text(audit(_load(FIX26))).splitlines()


# AC8
def test_ac8_text_block(capsys):
    code, out, _ = _run(capsys, "check", str(FIX26))
    lines = out.splitlines()
    assert code == 0 and out.isascii()
    assert lines[22] == "9 star-packs / 102 repos: 8 strong, 1 weak"
    assert len(lines) == 23 + 9
    assert lines[23].startswith(
        "star-pack (strong) x26 2026-12-21 stars=256 small=26/26: EstebanHartman68/solana-security-kit, "
    )
    assert any(
        ln.startswith("star-pack (weak) x12 2026-12-09 stars=1 small=4/12: InsideExploit/UhmMenu, ")
        for ln in lines[23:]
    )


# AC9
@pytest.mark.parametrize(
    ("path", "min_group", "groups", "repos"),
    [(FIX26, "4", 15, 126), (FIX26, "6", 6, 87), (FIX26, "2", 45, 192), (FIX25, "5", 8, 89)],
)
def test_ac9_min_group(capsys, path, min_group, groups, repos):
    s = _json(capsys, "check", str(path), "--min-group", min_group)["star_packs"]["summary"]
    assert (s["groups"], s["repos"]) == (groups, repos)


# AC10
@pytest.mark.parametrize("bad", ["1", "0", "-3"])
def test_ac10_min_group_usage_error(capsys, bad):
    code, out, err = _run(capsys, "check", str(SAMPLE), "--min-group", bad)
    assert (code, out) == (2, "")
    assert err.strip() == "error: --min-group must be >= 2"


def test_ac10_core_rejects_min_group_1():
    with pytest.raises(ValueError):
        star_packs({}, min_group=1)


# AC11a
def test_unit_four_of_a_kind_not_flagged():
    assert star_packs(_reg(4))["summary"]["groups"] == 0


# AC11b
def test_unit_five_large_repos_weak():
    r = star_packs(_reg(5, size_mb=50))
    assert r["summary"] == {"groups": 1, "repos": 5, "strong": 0, "weak": 1}
    g = r["groups"][0]
    assert (g["confidence"], g["small"], g["size"]) == ("weak", 0, 5)


# AC11c
def test_unit_same_stars_different_days_not_flagged():
    reg = {f"a{i}/r{i}": _row(day="2026-12-20") for i in range(3)}
    reg.update({f"b{i}/r{i}": _row(day="2026-12-21") for i in range(2)})
    assert star_packs(reg)["summary"]["groups"] == 0


# AC11d
def test_unit_80_percent_boundary():
    reg = _reg(4, size_mb=1)
    reg["big/one"] = _row(size_mb=2)
    assert star_packs(reg)["groups"][0]["confidence"] == "strong"
    reg = _reg(3, size_mb=1)
    reg.update({"big/one": _row(size_mb=2), "big/two": _row(size_mb=2)})
    assert star_packs(reg)["groups"][0]["confidence"] == "weak"


# AC11e
@pytest.mark.parametrize("bad_stars", ["133", True])
def test_unit_bad_stars_skipped(bad_stars):
    reg = _reg(5)
    reg["odd/one"] = _row(stars=bad_stars)
    r = star_packs(reg)
    assert r["groups"][0]["size"] == 5
    assert r["skipped"] == 1


def test_unit_missing_first_seen_skipped_and_missing_size_not_small():
    reg = _reg(5)
    del reg["owner0/repo0"]["size_mb"]
    reg["nofirst/seen"] = {"stars": 133, "size_mb": 0, "created_at": "2026-12-26T01:00:00Z"}
    reg["short/seen"] = _row(first_seen="2026-12")
    reg["not/a-dict"] = ["x"]
    reg["no-slash"] = _row()
    r = star_packs(reg)
    assert r["skipped"] == 4
    g = r["groups"][0]
    assert (g["size"], g["small"], g["confidence"]) == (5, 4, "strong")


# AC11f
def test_unit_row_without_created_at_still_joins():
    reg = _reg(4)
    row = _row()
    del row["created_at"]
    reg["late/joiner"] = row
    r = star_packs(reg)
    assert r["skipped"] == 0
    assert "late/joiner" in r["groups"][0]["repos"]
    assert audit(reg)["skipped"] == 1


# AC11g
def test_unit_pure_and_empty_format():
    reg = _reg(6)
    before = copy.deepcopy(reg)
    star_packs(reg)
    assert reg == before
    assert format_star_packs(star_packs({})) == "0 star-packs / 0 repos: 0 strong, 0 weak"


def test_unit_owners_case_insensitive_and_sort():
    reg = {"Bob/x": _row(), "bob/y": _row(), "alice/z": _row(), "Carol/w": _row(), "dave/v": _row()}
    g = star_packs(reg)["groups"][0]
    assert g["owners"] == 4
    assert g["repos"] == sorted(reg)


# AC12
def test_ac12_sample(capsys):
    sp = _json(capsys, "check", str(SAMPLE))["star_packs"]
    assert sp["summary"] == {"groups": 0, "repos": 0, "strong": 0, "weak": 0}
    code, out, _ = _run(capsys, "check", str(SAMPLE))
    lines = out.splitlines()
    assert code == 0
    assert lines[0] == "5 groups / 18 repos: 2 farm, 1 transfer, 1 rename, 1 burst"
    assert lines[-1] == "0 star-packs / 0 repos: 0 strong, 0 weak"


# AC13
def test_ac13_read_only(capsys):
    sha, mtime = hashlib.sha256(FIX26.read_bytes()).hexdigest(), FIX26.stat().st_mtime_ns
    _json(capsys, "check", str(FIX26), "--min-group", "3")
    assert hashlib.sha256(FIX26.read_bytes()).hexdigest() == sha
    assert FIX26.stat().st_mtime_ns == mtime


# AC14
def test_ac14_help_and_readme(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["check", "--help"])
    assert exc.value.code == 0
    assert "--min-group" in capsys.readouterr().out
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    for needle in ("star-pack", "--min-group", "star_packs", "size_mb"):
        assert needle in text, needle
