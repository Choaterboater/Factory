"""Part 2 acceptance criteria 3-15: the 2026-12-18 HTML star-farm wave (language-aware, drift-tolerant clusters,
dup-description, no-forks and tiny-no-forks). AC 1-2 and 16 are covered by the gates and test_scanner_spam_cli."""

import copy
import datetime as dt

import pytest

from conftest import EXPECTED, WAVE_CLEAN, WAVE_EXPECTED, WAVE_FLAGGED
from factory import agents, daemon, research, scanner, state

HTML_WAVE = ["NawazHamza/arma4-radar", "Whaaaazzuupppp/aion-2-lenoron-radar-hack",
             "abboumlikdj21-blip/eve-online-venolen-radar", "ashu001-001/ai-video-generator",
             "ismaco324/elden-ring-nsfw-mod"]
LOSSLESS = ["MemoryRookTunnel/Lossless-Scaling-Desktop", "feralsharkprovide/Lossless-Scaling-Desktop"]


def _scores(reg: dict) -> dict[str, tuple[int, list[str]]]:
    return {n: (e["spam_score"], e["spam_reasons"]) for n, e in reg.items()}


def _row(day: str = "2026-12-18", stars: int = 200, language: str | None = "HTML", **kw) -> dict:
    e = {"created_at": f"{day}T10:00:00Z", "stars": stars, "language": language, "description": "",
         "periods": ["daily"]}
    e.update(kw)
    return e


def _reg(stars: list[int], owners: list[str] | None = None, **kw) -> dict:
    owners = owners or [f"owner{i}" for i in range(len(stars))]
    return {f"{o}/repo{i}": _row(stars=s, **kw) for i, (o, s) in enumerate(zip(owners, stars, strict=True))}


# AC 3 (weights) lives in test_spam_score.test_constants.


def test_wave_alone_matches_table(wave):  # AC 4
    assert scanner.score_registry(wave) == 21
    assert _scores(wave) == WAVE_EXPECTED
    assert scanner.score_registry(wave) == 0


def test_sample_and_wave_together(sample, wave):  # AC 5
    reg = {**sample, **wave}
    assert scanner.score_registry(reg) == 40
    assert _scores(reg) == {**EXPECTED, **WAVE_EXPECTED}


def test_html_wave_needs_three_owners(wave):  # AC 6
    for n in HTML_WAVE[1:3] + HTML_WAVE[4:]:
        del wave[n]
    scanner.score_registry(wave)
    assert wave["NawazHamza/arma4-radar"]["spam_reasons"] == ["no-forks"]
    assert wave["NawazHamza/arma4-radar"]["spam_score"] == 1
    assert (wave["ashu001-001/ai-video-generator"]["spam_score"],
            wave["ashu001-001/ai-video-generator"]["spam_reasons"]) == (0, [])


def test_html_wave_star_drift_out_of_band(wave):  # AC 6
    wave["ashu001-001/ai-video-generator"]["stars"] = 137
    clusters = scanner.spam_clusters(wave)
    assert "ashu001-001/ai-video-generator" not in clusters
    assert set(HTML_WAVE) - {"ashu001-001/ai-video-generator"} <= clusters


@pytest.mark.parametrize(("stars", "hit"), [([100, 101, 103], True), ([100, 101, 104], False),
                                            ([49, 49, 49], False), ([50, 50, 50], True),
                                            ([133, 133, 136], True), ([133, 133, 137], False)])
def test_band_and_floor(stars, hit):  # AC 7
    reg = _reg(stars)
    assert scanner.spam_clusters(reg) == (set(reg) if hit else set())


def test_new_run_can_still_cluster():  # AC 7: 104 starts its own run, which clusters on its own
    reg = _reg([100, 101, 104, 104, 105])
    assert scanner.spam_clusters(reg) == {"owner2/repo2", "owner3/repo3", "owner4/repo4"}


@pytest.mark.parametrize("owners", [["one", "one", "ONE"], ["a", "b", "a"]])
def test_cluster_needs_distinct_owners(owners):  # AC 7
    assert scanner.spam_clusters(_reg([200, 200, 200], owners)) == set()


def test_rows_without_created_at_never_cluster():  # AC 7
    reg = _reg([200, 200, 200])
    for e in reg.values():
        e["created_at"] = ""
    reg["x/missing"] = {"stars": 200, "language": "HTML"}
    assert scanner.spam_clusters(reg) == set()


def test_language_is_part_of_the_key():  # AC 8
    reg = _reg([200, 200, 200])
    for e, lang in zip(reg.values(), ["HTML", "Python", ""], strict=True):
        e["language"] = lang
    assert scanner.spam_clusters(reg) == set()


def test_empty_none_and_missing_language_are_one_group():  # AC 8
    reg = _reg([200, 200, 200])
    a, b, c = reg.values()
    a["language"], b["language"] = "", None
    del c["language"]
    assert scanner.spam_clusters(reg) == set(reg)


def test_dup_description_fires_for_two_owners(wave):  # AC 9
    assert scanner.dup_descriptions(wave) == set(LOSSLESS)


def test_dup_description_one_owner_does_not_fire(wave):  # AC 9
    wave["MemoryRookTunnel/Lossless-Scaling-Copy"] = wave.pop(LOSSLESS[1])
    assert scanner.dup_descriptions(wave) == set()
    scanner.score_registry(wave)
    assert "dup-description" not in wave[LOSSLESS[0]]["spam_reasons"]


@pytest.mark.parametrize(("length", "hit"), [(39, False), (40, True)])
def test_dup_description_min_length(length, hit):  # AC 9
    desc = "Same Words " + "x" * (length - 11)
    assert len(" ".join(desc.lower().split())) == length
    reg = {"a/x": _row(description=desc), "b/y": _row(description=desc)}
    assert scanner.dup_descriptions(reg) == ({"a/x", "b/y"} if hit else set())


def test_dup_description_ignores_empty_and_missing():  # AC 9
    reg = {"a/x": _row(description=""), "b/y": _row(description=""), "c/z": _row(description=None),
           "d/w": {"stars": 1}}
    assert scanner.dup_descriptions(reg) == set()


def test_dup_description_normalises_case_and_whitespace():  # AC 9
    base = "Foo Bar is a versatile application for resizing every window"
    reg = {"a/x": _row(description=base.replace("Foo Bar", "Foo  Bar")),
           "b/y": _row(description="  " + base.lower().replace(" is ", "\tis\n"))}
    assert scanner.dup_descriptions(reg) == {"a/x", "b/y"}


@pytest.mark.parametrize(("stars", "forks", "size_kb", "reasons"), [
    (100, 0, None, ["no-forks"]),
    (99, 0, None, []),
    (1000, 10, None, []),
    (1001, 10, None, ["no-forks"]),
    (200, None, 10, []),
    (200, 0, 49, ["no-forks", "tiny-no-forks"]),
    (200, 0, 50, ["no-forks"]),
])
def test_no_forks_boundaries(stars, forks, size_kb, reasons):  # AC 10
    e = {"language": "Python", "stars": stars, "description": "a plain tool"}
    if forks is not None:
        e["forks"] = forks
    if size_kb is not None:
        e["size_kb"] = size_kb
    assert scanner.spam_check("someone/tool", e) == (sum(scanner.SPAM_WEIGHTS[r] for r in reasons), reasons)


def test_blood_with_forks_keeps_part1_score(sample):  # AC 11
    sample["anomalyco/blood"]["forks"] = 33
    scanner.score_registry(sample)
    assert _scores(sample)["anomalyco/blood"] == (3, ["no-language", "tiny-size"])


def _api(**kw) -> dict:
    r = {"full_name": "a/b", "html_url": "https://github.com/a/b", "clone_url": "c", "description": "d",
         "language": "Python", "stargazers_count": 10, "created_at": "2026-12-18T00:00:00+00:00", "size": 3}
    r.update(kw)
    return r


def test_merge_stores_forks_and_homepage():  # AC 12
    now = "2026-12-19T00:00:00+00:00"
    reg: dict = {}
    e = scanner.merge(reg, _api(forks_count=7, homepage="https://x.y"), "daily", now)
    assert (e["forks"], e["homepage"]) == (7, "https://x.y")

    reg = {}
    e = scanner.merge(reg, _api(homepage=None), "daily", now)
    assert "forks" not in e and e["homepage"] == ""

    reg = {"a/b": {"first_seen": now, "periods": [], "forks": 5}}
    e = scanner.merge(reg, _api(), "daily", now)
    assert e["forks"] == 5


def test_spam_check_still_pure(wave):  # AC 13
    name = "arkanapatrick/AI-Waifu-Generator"
    before = copy.deepcopy(wave[name])
    assert scanner.spam_check(name, wave[name], cluster=True, dup=True)[1] == [
        "same-day-cluster", "dup-description", "no-forks", "tiny-no-forks"]
    assert wave[name] == before
    assert scanner.spam_check(name, wave[name]) == (3, ["no-forks", "tiny-no-forks"])


@pytest.fixture
def scout(wave, monkeypatch):
    agents.seed()
    conn = state.open_db()
    monkeypatch.setattr(research, "collect", lambda topic, out, **k: None)
    monkeypatch.setattr(daemon.scanner, "load", lambda: copy.deepcopy(wave))

    def run(today: dt.date) -> list:
        before = {i["id"] for i in state.list_ideas(conn)}
        daemon.scout_job(conn, agents.find_agent("scout"), scan=lambda: None, today=today)
        return [i for i in state.list_ideas(conn) if i["id"] not in before and i["source"] == "trending"]

    run.conn = conn
    yield run
    conn.close()


@pytest.mark.parametrize(("today", "n"), [(dt.date(2026, 12, 18), 8), (dt.date(2026, 12, 19), 5)])
def test_scout_skips_the_wave(scout, today, n):  # AC 14
    assert scout(today) == []
    msgs = [e["message"] for e in state.events(scout.conn) if e["message"].startswith("Scout skipped")]
    assert len(msgs) == 1
    assert msgs[0].startswith(f"Scout skipped {n} spam-flagged repo(s): ")


def test_list_hides_the_wave(wave, monkeypatch, capsys):  # AC 15
    monkeypatch.setattr(scanner, "load", lambda: wave)
    monkeypatch.setattr(scanner, "save", lambda r: None)
    scanner.main(["list"])
    lines = capsys.readouterr().out.splitlines()
    rows = [ln for ln in lines if "★" in ln]
    assert len(rows) == 11
    assert {ln.split()[2] for ln in rows} == WAVE_CLEAN
    assert not WAVE_FLAGGED & {ln.split()[2] for ln in rows}
    assert lines[-1] == "hidden: 10 flagged as spam (factory list --all to show)"
