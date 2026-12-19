PASS

# TESTS: fix the search words for "Learn from trending repo" research

Tested 2026-12-19 by Sentinel against SPEC.md, in worktree `D:\factory\worktrees\internal-fix-search-words-learn`.
GATES.md: no install/build/test commands found, so the factory gates were skipped. The checks below are the gates
for this job. App code was not changed.

## Commands run (from the repo root)

| command | result |
|---|---|
| `python -m pytest -q tests/test_idea_research.py` | `24 passed, 6 subtests passed` |
| `python -m unittest discover -s tests` | `Ran 166 tests … OK (skipped=1)` |
| `python -m pytest -q projects/internal/fix-search-words-learn/tests` (tester probes) | `15 passed` |
| `test_idea_research` run with `research.http` and `urllib.request.urlopen` patched to raise | `24 tests, 0 failures, 0 errors` |
| `git diff --stat origin/main` | only `factory/daemon.py`, `factory/research.py`, `tests/test_idea_research.py` (+ this folder, untracked) |

## Acceptance criteria

| # | criterion | result | evidence |
|---|---|---|---|
| 1 | focused file passes, ≥ 20 tests | PASS | 24 passed (was 10) |
| 2 | six live texts → exact strings | PASS | `test_trending_idea_{24,23,18,11,5,1}`; the full texts in `LIVE` match SPEC AC 2 word for word |
| 3 | shape test: name first, ≤ 5 words, no learn/trending/owner/digits | PASS | `test_trending_query_shape` (6 subtests) |
| 4 | `owner/my-tool:` and `owner/my-tool` → `my tool` | PASS | `test_trending_without_description` |
| 5 | `trending_repo` parse and `None` cases | PASS | `test_trending_repo_parse` (also covers `""`, `None`, case and multi-line) |
| 6 | the six existing `TopicTest` tests are unchanged and pass | PASS | diff shows only additions in `TopicTest`; all pass |
| 7 | `collect` with stub `get` requests `/repos/wrong-nebula/sculta/issues`, result `{"github": "0 items"}`; without `repo` no `/issues` | PASS | `CollectTest` (also patches `research.http` to raise) |
| 8 | daemon: meta repo → topic `sculta pure rust 3d`, `repo="wrong-nebula/sculta"` | PASS | `test_scout_passes_trending_repo_from_meta` |
| 9 | daemon: no meta → `repo="tiann/iDroid"` from the text | PASS | `test_scout_parses_repo_from_text_without_meta` |
| 10 | plain idea → `repo=None`; the old scout tests still pass | PASS | `test_scout_plain_idea_has_no_repo`, `test_scout_researches_each_idea_once`, `test_scout_skips_held_ideas` |
| 11 | `unittest discover` OK, ≥ 162 tests | PASS | 166 tests, OK (skipped=1) |
| 12 | diff lists only the three files and this folder | PASS (see note) | `git diff --stat origin/main`: the three files only |
| 13 | no test touches the network | PASS | full focused file passes with `research.http` and `urlopen` patched to raise |

**Note on AC 12.** Run literally, `git diff --stat main` also lists `CATALOG.md` and `registry.json`. Those files come
from commit `3c587e5 factory: daily scan 2026-12-19` (factory-bot), which is already on `origin/main`. Only the local
`main` ref is behind. The builder's changes, which are still uncommitted, touch only the three allowed files. The
PR step should compare against `origin/main`, or fast-forward local `main` first, so the PR diff stays at three files.

## Tester probes (`projects/internal/fix-search-words-learn/tests/test_tester_probes.py`)

These are in addition to the builder's tests and are not part of CI. They use a separate reference implementation
written from the F2 text alone:

- A Hypothesis property test (400 random owners, names and descriptions with units, digits, filler, `3d` and
  newlines) checks that `topic()` matches the reference exactly, has ≤ 5 words and no double spaces, and that
  `trending_repo` round-trips the repo name.
- Edge cases: an owner word in the description is dropped; a name word is not repeated; a name with more than 5
  words is capped at 5 with no description words; 4 name words leave 1 slot; `12 MB 3.5 GB v` is dropped while
  `3d web3 x86` is kept; a description that is all junk gives just the name; multi-line text, an upper-case prefix
  and `name:desc` with no space after the colon all work; a name made only of separators (`o/---`) doesn't crash;
  `"... a/b extra words"`, `"We should learn from trending repo …"` and a repo with no slash all return `None`.
- Daemon: when `meta.repo` and the text disagree, `meta.repo` wins. `research_get` and `days=30` are still passed
  through. Running the real `collect()` from `scout_job` with a stub `get` requests both the sculta issues URL and
  the `sculta pure rust 3d` search.
- Mutation check: two bugs were planted in a backup copy of `research.py`, then the original was restored (diff
  stat unchanged). A cap of 4 description words instead of 3 was caught by the reference property test. Not
  dropping owner words was caught by `test_owner_word_in_description_dropped`.

## Not checked (out of scope or not a criterion)

- Live hit counts. SPEC says the live `collect` for idea-24 is optional and not a criterion; the builder's README
  reports HN 2 and GitHub 39. No live call was made in testing.
- CI on GitHub (no PR yet): the tests are `unittest.TestCase` classes, and `unittest discover` picked them up
  locally (166 tests).
