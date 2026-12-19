"""Sentinel's independent checks for Part 2 (SPEC.md AC 5-15). A small reference model written from the spec text
alone is compared against factory.scanner on thousands of seeded random registries, plus edge cases the builder's
test_wave.py leaves out (owner case, input order, every wave row's purity, Scout filing nothing at all)."""

import collections
import copy
import datetime as dt
import random

import pytest

from conftest import EXPECTED, WAVE_CLEAN, WAVE_EXPECTED, WAVE_FLAGGED
from factory import agents, daemon, research, scanner, state

# ---- reference model, transcribed from SPEC.md "Rule changes" (integer maths, no floats) ----


def ref_clusters(reg: dict) -> set[str]:
    groups: dict = collections.defaultdict(list)
    for name, e in reg.items():
        if not e.get("created_at"):
            continue
        groups[(e["created_at"][:10], e.get("language") or "")].append(name)
    out: set[str] = set()
    for names in groups.values():
        rows = sorted(names, key=lambda n: (reg[n].get("stars") or 0, n))
        runs: list[tuple[int, list[str]]] = []
        for n in rows:
            s = reg[n].get("stars") or 0
            if not runs or s * 100 > runs[-1][0] * 102 + 100:
                runs.append((s, []))
            runs[-1][1].append(n)
        for base, run in runs:
            if len(run) >= 3 and len({n.split("/")[0].lower() for n in run}) >= 3 and base >= 50:
                out.update(run)
    return out


def ref_dups(reg: dict) -> set[str]:
    by_key: dict = collections.defaultdict(set)
    for name, e in reg.items():
        key = " ".join((e.get("description") or "").lower().split())[:60]
        if len(key) >= 40:
            by_key[key].add(name)
    return {n for names in by_key.values() if len({x.split("/")[0].lower() for x in names}) >= 2 for n in names}


def ref_fork_reasons(e: dict) -> list[str]:
    forks, stars, size_kb = e.get("forks"), e.get("stars") or 0, e.get("size_kb")
    nf = forks is not None and stars >= 100 and forks * 100 < stars
    return (["no-forks"] if nf else []) + (["tiny-no-forks"] if nf and size_kb is not None and size_kb < 50 else [])


OWNERS = ["Ann", "ann", "bob", "Cy", "dee", "eve", "FOO", "foo"]
DESCS = ["", None, "short", "A Generator Of Waifu Images For Everyone Who Wants One Today",
         "a  generator of waifu images for everyone who wants one today, extra tail",
         "x" * 39, "X" * 40, "  " + "y" * 40]


def _random_reg(rng: random.Random) -> dict:
    reg = {}
    base = rng.choice([1, 49, 50, 100, 133, 495, 1000])
    for i in range(rng.randint(0, 12)):
        e = {"stars": rng.choice([base + rng.randint(-2, 12), None, 0]) if rng.random() < 0.1
             else base + rng.randint(-2, 12),
             "description": rng.choice(DESCS), "periods": ["daily"]}
        if rng.random() < 0.9:
            e["created_at"] = rng.choice(["2026-12-18T01:00:00Z", "2026-12-18T23:00:00Z", "2026-12-17T00:00:00Z", ""])
        lang = rng.choice(["HTML", "Python", "", None, "<missing>"])
        if lang != "<missing>":
            e["language"] = lang
        if rng.random() < 0.6:
            e["forks"] = rng.choice([0, 1, 2, 10, 50])
        if rng.random() < 0.6:
            e["size_kb"] = rng.choice([0, 7, 49, 50, 299])
        reg[f"{rng.choice(OWNERS)}/r{i}"] = e
    return reg


@pytest.mark.parametrize("seed", range(20))
def test_random_registries_match_reference(seed):  # AC 7-10 as a property
    rng = random.Random(seed)
    for _ in range(250):
        reg = _random_reg(rng)
        assert scanner.spam_clusters(reg) == ref_clusters(reg), reg
        assert scanner.dup_descriptions(reg) == ref_dups(reg), reg
        for name, e in reg.items():
            reasons = scanner.spam_check(name, e)[1]
            assert [r for r in reasons if r in ("no-forks", "tiny-no-forks")] == ref_fork_reasons(e), (name, e)


def test_reference_agrees_with_spec_table(wave):
    """The reference model reproduces the Fixture 2 cluster/dup columns, so it is a fair oracle."""
    exp_cl = {n for n, (_, r) in WAVE_EXPECTED.items() if "same-day-cluster" in r}
    exp_dup = {n for n, (_, r) in WAVE_EXPECTED.items() if "dup-description" in r}
    assert (ref_clusters(wave), ref_dups(wave)) == (exp_cl, exp_dup)


# ---- edge cases ----

def test_owner_case_is_folded_for_clusters_and_dups():  # AC 7, AC 9 (case-insensitive owners)
    row = {"created_at": "2026-12-18T00:00:00Z", "language": "HTML", "stars": 200,
           "description": "A shared description that is long enough to count here"}
    reg = {"Foo/a": dict(row), "foo/b": dict(row), "FOO/c": dict(row)}
    assert scanner.spam_clusters(reg) == set()
    assert scanner.dup_descriptions(reg) == set()
    reg["bar/d"] = dict(row)
    assert scanner.dup_descriptions(reg) == set(reg)
    assert scanner.spam_clusters(reg) == set()  # still only 2 distinct owners


def test_description_key_is_cut_at_60_chars():  # AC 9: only the first 60 normalised chars count
    head = "z" * 60
    reg = {"a/x": {"description": head + " one tail"}, "b/y": {"description": head + " other tail"}}
    assert scanner.dup_descriptions(reg) == {"a/x", "b/y"}


@pytest.mark.parametrize("order", ["sample-first", "wave-first"])
def test_union_is_order_independent(sample, wave, order):  # AC 5
    reg = {**sample, **wave} if order == "sample-first" else {**wave, **sample}
    scanner.score_registry(reg)
    assert {n: (e["spam_score"], e["spam_reasons"]) for n, e in reg.items()} == {**EXPECTED, **WAVE_EXPECTED}


def test_ai_video_at_137_others_keep_cluster(wave):  # AC 6, scored end to end
    wave["ashu001-001/ai-video-generator"]["stars"] = 137
    scanner.score_registry(wave)
    assert "same-day-cluster" not in wave["ashu001-001/ai-video-generator"]["spam_reasons"]
    for n in ["NawazHamza/arma4-radar", "Whaaaazzuupppp/aion-2-lenoron-radar-hack",
              "abboumlikdj21-blip/eve-online-venolen-radar", "ismaco324/elden-ring-nsfw-mod"]:
        assert "same-day-cluster" in wave[n]["spam_reasons"], n


def test_every_wave_row_is_pure(wave):  # AC 13
    for name, e in wave.items():
        before = copy.deepcopy(e)
        scanner.spam_check(name, e, cluster=True, dup=True)
        scanner.spam_check(name, e)
        assert e == before, name


def test_merge_homepage_missing_and_forks_refresh():  # AC 12
    now = "2026-12-19T00:00:00+00:00"
    api = {"full_name": "a/b", "html_url": "u", "clone_url": "c", "description": "d", "language": "Python",
           "stargazers_count": 10, "created_at": "2026-12-18T00:00:00+00:00", "size": 3}
    reg = {"a/b": {"first_seen": now, "periods": [], "forks": 5}}
    e = scanner.merge(reg, api, "daily", now)
    assert (e["forks"], e["homepage"]) == (5, "")
    e = scanner.merge(reg, {**api, "forks_count": 7}, "daily", now)
    assert e["forks"] == 7 and reg["a/b"]["forks"] == 7
    # forks_count 0 is the wave's own signature: "in the API object" must store it, not treat 0 as absent
    e = scanner.merge(reg, {**api, "forks_count": 0}, "daily", now)
    assert e["forks"] == 0


@pytest.mark.parametrize(("today", "n"), [(dt.date(2026, 12, 18), 8), (dt.date(2026, 12, 19), 5)])
def test_scout_files_nothing_from_the_wave(wave, monkeypatch, today, n):  # AC 14
    agents.seed()
    conn = state.open_db()
    try:
        monkeypatch.setattr(research, "collect", lambda topic, out, **k: None)
        monkeypatch.setattr(daemon.scanner, "load", lambda: copy.deepcopy(wave))
        before = {i["id"] for i in state.list_ideas(conn)}
        daemon.scout_job(conn, agents.find_agent("scout"), scan=lambda: None, today=today)
        new = [i for i in state.list_ideas(conn) if i["id"] not in before]
        assert not [i for i in new if i["source"] == "trending"]
        assert not any(name in i["title"] for i in new for name in wave)
        msgs = [e["message"] for e in state.events(conn) if e["message"].startswith("Scout skipped")]
        assert len(msgs) == 1 and msgs[0].startswith(f"Scout skipped {n} spam-flagged repo(s): ")
    finally:
        conn.close()


def test_list_all_and_spam_views(wave, monkeypatch, capsys):  # AC 15 (and the other two views stay consistent)
    monkeypatch.setattr(scanner, "load", lambda: wave)
    monkeypatch.setattr(scanner, "save", lambda r: None)

    def names(argv: list[str]) -> tuple[set[str], list[str]]:
        scanner.main(argv)
        lines = capsys.readouterr().out.splitlines()
        return {ln.split()[2] for ln in lines if "★" in ln}, lines

    shown, lines = names(["list"])
    assert shown == WAVE_CLEAN and len([ln for ln in lines if "★" in ln]) == 11
    assert lines[-1] == "hidden: 10 flagged as spam (factory list --all to show)"
    assert names(["list", "--spam"])[0] == WAVE_FLAGGED
    assert names(["list", "--all"])[0] == set(WAVE_EXPECTED)
