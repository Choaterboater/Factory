"""AC 3-8: spam_check / score_registry on the fixture registry."""

import copy

import pytest

from conftest import CLEAN, EXPECTED
from factory import scanner

GTA = [n for n in EXPECTED if "GTA6-Vice-City" in n]


def test_fixture_scores_match_spec(sample):
    assert scanner.score_registry(sample) == 19
    got = {n: (e["spam_score"], e["spam_reasons"]) for n, e in sample.items()}
    assert got == EXPECTED
    assert scanner.score_registry(sample) == 0  # idempotent


def test_score_is_sum_of_weights_in_order(sample):
    scanner.score_registry(sample)
    order = list(scanner.SPAM_WEIGHTS)
    for e in sample.values():
        reasons = e["spam_reasons"]
        assert e["spam_score"] == sum(scanner.SPAM_WEIGHTS[r] for r in reasons)
        assert len(reasons) == len(set(reasons))
        assert reasons == sorted(reasons, key=order.index)


def test_constants():
    assert (scanner.SPAM_FLAG, scanner.SPAM_CLUSTER_MIN, scanner.SPAM_TINY_KB, scanner.SPAM_TINY_STARS,
            scanner.SPAM_VELOCITY) == (2, 3, 50, 1000, 1000)
    assert list(scanner.SPAM_WEIGHTS) == [
        "owner-year", "no-language", "velocity", "free-api", "banner-readme", "enhanced-fork",
        "tiny-size", "same-day-cluster", "unsafe-keyword", "crypto-bait", "legacy-bait",
        "dup-description", "no-forks", "tiny-no-forks"]
    assert [scanner.SPAM_WEIGHTS[k] for k in ("dup-description", "no-forks", "tiny-no-forks")] == [2, 1, 2]
    assert (scanner.SPAM_CLUSTER_FLOOR, scanner.SPAM_CLUSTER_OWNERS, scanner.SPAM_CLUSTER_BAND_PCT,
            scanner.SPAM_DUP_CHARS, scanner.SPAM_DUP_MIN, scanner.SPAM_DUP_OWNERS,
            scanner.SPAM_NOFORK_STARS) == (50, 3, 2, 60, 40, 2, 100)


def test_spam_check_is_pure(sample, monkeypatch):
    def boom(*a, **k):
        raise AssertionError("spam_check must not touch the network")

    monkeypatch.setattr(scanner, "gh_get", boom)
    for name, e in sample.items():
        before = copy.deepcopy(e)
        scanner.spam_check(name, e, cluster=name in GTA)
        assert e == before


def test_cluster_needs_three(sample):
    for n in GTA[:2]:
        del sample[n]
    scanner.score_registry(sample)
    for n in GTA[2:]:
        assert (sample[n]["spam_score"], sample[n]["spam_reasons"]) == (1, ["no-language"])


def test_cluster_ignores_rows_with_language(sample):
    twin = copy.deepcopy(sample[GTA[0]]) | {"language": "Python", "description": "A real tool."}
    sample["someone/real-tool"] = twin
    scanner.score_registry(sample)
    assert (twin["spam_score"], twin["spam_reasons"]) == (0, [])
    assert all(sample[n]["spam_score"] == 3 for n in GTA)


def test_tiny_size_needs_size_kb(sample):
    del sample["anomalyco/blood"]["size_kb"]
    scanner.score_registry(sample)
    assert (sample["anomalyco/blood"]["spam_score"], sample["anomalyco/blood"]["spam_reasons"]) == (1, ["no-language"])


@pytest.mark.parametrize(("size_kb", "stars", "fires"), [(49, 1001, True), (50, 1001, False), (49, 1000, False)])
def test_tiny_size_bounds(size_kb, stars, fires):
    e = {"language": "Go", "description": "x", "stars": stars, "size_kb": size_kb}
    assert ("tiny-size" in scanner.spam_check("a/b", e)[1]) is fires


@pytest.mark.parametrize("name", sorted(CLEAN | {"RitOnchain/awesome-free-ai-apis", "QwenLM/Qwen-SVG", "morluto/rea",
                                                 "kiyo2010/Fujitsu-Kozuchi-PHOTON-Rebuilt-Ver"}))
def test_clean_descriptions_stay_clean_under_another_name(sample, name):
    """Keyword traps (Unlimited, Wallet, free-ai-apis) don't push a real repo's description over the line."""
    e = sample[name]
    score, reasons = scanner.spam_check("plainowner/plain-tool", e)
    # the name-only signals (owner-year) drop out with the new name; everything else is the description's
    want = [r for r in EXPECTED[name][1] if r != "owner-year"]
    assert reasons == want
    assert score == sum(scanner.SPAM_WEIGHTS[r] for r in want)
    assert score < scanner.SPAM_FLAG


def test_rescore_after_rule_change():
    reg = {"a/b": {"language": "Go", "stars": 10, "description": "A jailbreak prompt pack",
                   "spam_score": 0, "spam_reasons": []}}
    assert scanner.score_registry(reg) == 1
    assert (reg["a/b"]["spam_score"], reg["a/b"]["spam_reasons"]) == (3, ["unsafe-keyword"])


# --- Boundary tests added by Sentinel (each one kills a planted mutant the tests above let through) ---


def test_cluster_of_exactly_three(sample):
    """SPAM_CLUSTER_MIN = 3 is inclusive (kills `> SPAM_CLUSTER_MIN`)."""
    del sample[GTA[0]]
    scanner.score_registry(sample)
    for n in GTA[1:]:
        assert (sample[n]["spam_score"], sample[n]["spam_reasons"]) == (3, ["no-language", "same-day-cluster"])


def test_score_of_exactly_flag_is_flagged():
    """A row scoring exactly SPAM_FLAG (2) is flagged (kills `> SPAM_FLAG`)."""
    e = {"language": "Go", "description": "An unofficial fork of foo", "stars": 10}
    reg = {"a/b": e}
    scanner.score_registry(reg)
    assert (e["spam_score"], e["spam_reasons"]) == (2, ["enhanced-fork"])
    assert scanner.flagged(e)
    assert not scanner.flagged({"spam_score": 1})


@pytest.mark.parametrize(("spd", "fires"), [(1000, False), (1000.1, True), (None, False)])
def test_velocity_bound(spd, fires):
    e = {"language": "Go", "description": "x", "stars_per_day": spd}
    assert ("velocity" in scanner.spam_check("a/b", e)[1]) is fires


@pytest.mark.parametrize(("desc", "fires"), [("carefree api client", False), ("free api keys", True),
                                             ("Free LLM API list", True), ("freeapi hub", True)])
def test_free_api_word_boundary(desc, fires):
    assert ("free-api" in scanner.spam_check("a/b", {"language": "Go", "description": desc})[1]) is fires


def test_unsafe_keyword_matches_the_key():
    """unsafe-keyword searches `key + " " + description`, so a keyword only in the repo name fires."""
    assert scanner.spam_check("a/llm-jailbreak-pack", {"language": "Go", "description": "Prompts."}) == (
        3, ["unsafe-keyword"])
    assert scanner.spam_check("nsfwlabs/tool", {"language": "Go", "description": "Prompts."}) == (3, ["unsafe-keyword"])
