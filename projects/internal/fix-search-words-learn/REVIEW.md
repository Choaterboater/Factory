PASS

# REVIEW: fix the search words for "Learn from trending repo" research

Reviewed 2026-12-19 by Sentinel against SPEC.md. The changes are uncommitted in `factory/research.py`,
`factory/daemon.py` and `tests/test_idea_research.py`. The project folder holds docs only.

## Gates re-run (from the repo root)

- `python -m pytest -q tests/test_idea_research.py`: 24 passed, 6 subtests passed
- `python -m unittest discover -s tests`: Ran 166 tests, OK (skipped=1)

## What I checked

- **F1 `trending_repo`** (`factory/research.py:26-34`): the regex matches the spec exactly (case-insensitive
  prefix, DOTALL, optional colon and description). It handles `None` and `""`. Both `topic()` and the daemon use it.
- **F2 trending branch** (`factory/research.py:37-61`): I traced rules 1–5 by hand. The name is split on `-_.`
  with at most 5 words. Description tokens are `[a-z0-9]+`. The dropped tokens are STOP, FILLER, units, digits-only
  and one-letter tokens, plus name and owner words and repeats. There are at most 3 extra words and 5 in total. The
  branch returns before the generic path, so the generic path is unchanged and the six old `TopicTest` tests still
  pass. All six live ideas give the exact strings in the spec table.
- **F3 daemon** (`factory/daemon.py:392-393`): `repo = meta.repo or trending_repo(text)`. It is passed to
  `collect` and the `get=research_get` passthrough is kept. A plain idea gets `repo=None`, which `research.github()`
  already treats as "no issues fetch".
- **Other callers of `topic()`**: `factory/pipeline.py:416` calls `topic(goal["title"])` with build-goal titles. Those
  titles don't start with "Learn from trending repo", so their behaviour is unchanged.
- **F4 / AC 13**: `CollectTest` stubs `get` and patches `research.http` to raise. The daemon tests patch
  `research.collect`. No test touches the network.
- **AC 12**: the diff against `origin/main` touches only the three allowed files (see the TESTS.md note about local
  `main` being behind).

No acceptance criterion was skipped or faked, and I found no bugs on the inputs the spec covers.

## Later

- A repo name with no word characters after splitting (e.g. `owner/...`) and no usable description makes `topic()`
  return `""`. The old `test_never_empty` contract covers only the generic path. Fall back to the raw name, or
  to the generic path, when the result is empty. GitHub names like this are very rare.
- Non-ASCII descriptions get broken into fragments: `résumé café` becomes `sum caf`. That follows the spec's
  `[a-z0-9]+` rule exactly, but `[^\W_]+` with a length ≥ 2 filter would keep real words. Worth a follow-up if
  trending descriptions in other languages show up.
- A trending text without the colon but with words after the name (`… owner/name extra`) doesn't match and falls
  through to the old generic query. The scanner always writes the colon, so this only matters for hand-filed ideas.
- The PR step should diff against `origin/main`, or fast-forward local `main` first, so the PR shows only the three
  files.
