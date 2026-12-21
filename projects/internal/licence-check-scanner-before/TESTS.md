FAIL

# TESTS: licence check in the scanner (idea #32)

Sentinel, 2026-12-21. All commands run from the worktree root `D:\factory\worktrees\internal-licence-check-scanner-before`.
`origin/main` = `5dad7fb`, branch head = `5dad7fb` (no commits on the branch; all work is in the worktree only).

New acceptance tests: `tests/test_licence_acceptance.py` (20 tests, written from SPEC.md, independent of the
builder's tests). Scan tests go through the real `factory scan` command against a real temp `registry.json`. `urlopen` and
`gh_get` are patched to raise, so no test makes a network call. C13 runs `python -m factory` as a subprocess against a
temp `FACTORY_HOME`.

Mutation check: changing `url=e.get("url")` back to `html_url` and `LICENCE_FETCH_CAP` to 21 makes the C10 and C7 tests fail.
Files restored afterwards.

## Summary

| # | Criterion | Result |
|---|---|---|
| 1 | unittest ≥ 167 tests, 0 fail; pytest passes | PASS for the builder's code: 188 tests OK (skipped=1). With Sentinel's tests, 208 run and 2 fail (F1, F4 below) |
| 2 | `factory/licence.py` stdlib only; `pyproject.toml` unchanged | PASS (`import re` only; pyproject has no diff) |
| 3 | fixtures ≤ 40 lines, 7 cases with right verdicts | PASS |
| 4 | "Claude Martin" MIT → ok; awesome-list "Claude Code" CC BY-NC → ideas-only | PASS |
| 5 | MITNC block despite MIT grant | PASS |
| 6 | SPDX-only verdicts; NOASSERTION never ok | PASS |
| 7 | 25 NOASSERTION → exactly 20 fetches, 5 "not read yet", second scan fetches those 5 | PASS |
| 8 | 14-day cache; 15-day-old re-fetched; GPL-3.0 never fetched (plus SPDX-change re-fetch) | PASS |
| 9 | fetch `None`/404 → review "not found", scan does not raise | PASS (stubbed and a real `HTTPError` 404 through the default fetch) |
| 10 | `scout_job` F3 worked example | PASS |
| 11 | block `new` idea dismissed; built/held kept; research skips it | PASS |
| 12 | `harvest()` gate for bare `owner/repo` names | PASS |
| 13 | `list --licence block` shows only block; CATALOG.md and HTML get a `Verdict` column | PASS |
| 14 | existing tests in `test_scanner.py`/`test_idea_research.py` unchanged | PASS (0 removed lines in the diff) |
| 15 | branch diff touches only allowed files | PASS on content (the worktree changes touch only allowed paths), but see 16: the branch diff is currently **empty** |
| 16 | `git status --short -- factory tests skills scripts` empty; code committed | **FAIL** |
| F1 | Spec F1 rule 3: ok needs a *core grant* (probe) | **FAIL** |
| F4 | Spec F4: harvest gate catches a blocked repo cited by URL (probe) | **FAIL** |

## Failures

### 16. The code is not committed, and the shipper will not commit it

```
$ git status --short -- factory tests skills scripts
 M factory/daemon.py
 M factory/scanner.py
 M tests/test_idea_research.py
 M tests/test_scanner.py
?? factory/licence.py
?? tests/fixtures/
?? tests/test_licence.py
?? tests/test_licence_acceptance.py
$ git diff --name-only origin/main...HEAD | wc -l
0
```

The README says "the shipper commits", but that is wrong for this job. `Pipeline.ship()` (`factory/pipeline.py:519`)
passes `paths=[self.rel, ".github/workflows/..."]` to `github.ship()`, which runs `git add -A <paths>`. Only
`projects/internal/licence-check-scanner-before/` would be staged. `factory/licence.py`, the `scanner.py`/`daemon.py`
changes, the tests and the fixtures would be left out of the PR. **Fix:** commit them on the branch (builder task 5),
including `tests/test_licence_acceptance.py`.

### F1. A CC-BY-SA (copyleft) licence text is classified `ok`

`GRANTS` matches CC0 with a bare `\bCC0\b`. Every Creative Commons 4.0 legal text mentions "the CC0 Public Domain
Dedication" in its preamble. So for a `NOASSERTION` repo whose LICENSE is CC BY-SA 4.0 (ShareAlike: copyleft, which the
SPDX path classifies `ideas-only`), the text path says `ok`, which allows copying code. Spec rule 3 asks for the *core grant*
of CC0, not a mention of it. A probe against GitHub's full licence texts (`/licenses/<key>`) gave:

```
cc-by-sa-4.0.json      ok         permissive       permissive grant in the licence file (CC0)
cc-by-4.0.json         ok         permissive       permissive grant in the licence file (CC0)    (ok is right here, but only by accident)
gpl-3.0.json           ideas-only proprietary      proprietary licence (proprietary)              (verdict fine, category wrong)
```

```
FAIL: test_f1_cc_by_sa_text_mentioning_cc0_is_not_ok (test_licence_acceptance.F1CopyleftTextProbe)
    self.assertNotEqual(licence_verdict("NOASSERTION", t)["verdict"], "ok")
AssertionError: 'ok' == 'ok'
```

**Fix:** match CC0's grant language (e.g. "CC0 1.0 Universal" together with "waive"/"dedicat… to the public domain"),
not a bare `CC0`. Treat `ShareAlike`/`BY-SA` text as copyleft `ideas-only`, as the SPDX path does.

### F4. The harvest gate misses a blocked repo cited by its GitHub URL

`REPO_TOKEN` has the lookbehind `(?<![\w.-])`, so in `https://github.com/the-shop/mitnc` it matches
`github.com/the-shop` and never `the-shop/mitnc`. Scout cites repos by URL most of the time, so
`SKILL: qux: technique from https://github.com/the-shop/mitnc` creates the skill. That is exactly what F4 is meant to stop.

```
FAIL: test_f4_harvest_gate_catches_a_github_url_of_a_blocked_repo (test_licence_acceptance.DaemonCriteria)
    self.assertEqual(blocked_repo("technique from https://github.com/the-shop/mitnc", self.HREG), "the-shop/mitnc")
AssertionError: None != 'the-shop/mitnc'
```

Other forms work: `from the-shop/mitnc`, `(the-shop/mitnc)`, `` `the-shop/mitnc` ``, `the-shop/mitnc's`, `The-Shop/MITNC`.
**Fix:** also match `github.com/<owner>/<repo>` (strip the host, then look up the key) in `repo_refs`.

## Notes for the reviewer (not failures)

- **A block can decay to review under the cap.** `check_licences` sets every left-over stale `NOASSERTION` entry to
  `review / "licence file not read yet"`, overwriting a previous `block`. The spec asks for exactly this, but for those
  days `blocked_repo()` (which only honours a stored `block`) lets a SKILL/IDEA line for that repo through. Suggest keeping
  the previous verdict when it was `block` and only clearing `checked_at`.
- Each daily Scout run logs one "skipped" event for every blocked repo ranked above the 5th filed one. That is fine today,
  but it repeats every day.
- Old ideas keep `url: null` (out of scope, documented in README).

## Commands and output

```
$ python -m unittest discover -s tests
Ran 208 tests in 28.683s
FAILED (failures=2, skipped=1)          # the 2 failures are F1 and F4 above; builder's 188 all pass (GATES.md)

$ python -m pytest tests -q
2 failed, 205 passed, 1 skipped, 18 subtests passed in 29.16s

$ git diff tests/test_scanner.py tests/test_idea_research.py | grep -cE "^-[^-]"
0
```
