# Fix the search words for "Learn from trending repo" research

A change to the factory itself (see SPEC.md). This folder only holds the spec, the research and this README.
The code lives at the repo root:

- `factory/research.py`: `TRENDING` regex, `trending_repo(text)` → `"owner/name"` or `None`, and a trending
  branch at the top of `topic()`. That branch uses the repo name's words plus up to 3 description words, 5 words
  at most, and drops the owner, digits-only tokens, size units, one-letter tokens, `STOP` and `FILLER` words.
- `factory/daemon.py` `scout_job`: passes `repo=meta.repo or research.trending_repo(text)` to
  `research.collect`, so the trigger repo's own issues are fetched.
- `tests/test_idea_research.py`: the six live idea texts, the `trending_repo` parse, a `CollectTest` with a stub
  `get`, and three Scout daemon tests. No test touches the network.

| idea | before | after |
|---|---|---|
| 24 | `learn trending wrong nebula sculta 1` | `sculta pure rust 3d` |
| 23 | `learn trending morluto rea reverse engineer` | `rea reverse engineer anything` |

## Install

Standard library only. The tests need `pytest` (`python -m pip install pytest`); the CI runner uses `unittest`.
The tester's probes in this folder also need Hypothesis (`python -m pip install hypothesis`).

## Run

From the repo root:

```
python -c "from factory import research; print(research.topic('Learn from trending repo morluto/rea: Reverse engineer anything'))"
python -m factory research "sculta pure rust 3d" --repo wrong-nebula/sculta --out research-sculta
```

## Test

From the repo root:

```
python -m pytest -q tests/test_idea_research.py     # 24 passed
python -m unittest discover -s tests                 # 166 tests, OK (skipped=1)
python -m pytest -q projects/internal/fix-search-words-learn/tests   # 15 passed (tester probes, not in CI)
```

All three were re-run on 2026-12-19 after the final edit with the counts shown. No test touches the network.

Live check (not a test), 2026-12-19, idea-24 with `sources=["hackernews","github"]`: HN 2 items, GitHub 39 items
(before: 0 and 0).

## What testing and review found

- **TESTS.md** (Sentinel): all 13 acceptance criteria pass. The tester added `tests/test_tester_probes.py` here: a
  Hypothesis property test against a reference implementation written from the spec, edge cases (owner words in the
  description, name longer than 5 words, units vs `3d`/`web3`, multi-line text) and a daemon run of the real
  `collect()` with a stub `get`. Two planted mutations in `research.py` were both caught.
- **REVIEW.md** (Sentinel): no bugs on the inputs the spec covers; the generic `topic()` path and the other caller
  (`factory/pipeline.py:416`, build-goal titles) are unchanged.

## Known limits

Each was checked against the code on 2026-12-19 (`factory/research.py:36-48`, `_trending_topic`).

- A repo name with no word characters (`Learn from trending repo owner/...`) and no usable description gives an
  empty query `""`. Such GitHub names are very rare; if one shows up, research it with an explicit
  `python -m factory research "<words>" --repo owner/name`.
- Non-ASCII descriptions break into fragments: `o/x: résumé café tool` gives `x sum caf`. This follows the spec's
  `[a-z0-9]+` rule; a `[^\W_]+` rule would keep real words.
- A trending text with words after the name but no colon (`… owner/name extra`) doesn't match and falls back to the
  old generic query. Scout always writes the colon, so this only affects hand-filed ideas; add the colon.
- `git diff --stat main` in this worktree also lists `CATALOG.md` and `registry.json`, because the local `main` ref is
  behind `origin/main` (commit `3c587e5`). Diff against `origin/main`: it shows only the three changed files.
