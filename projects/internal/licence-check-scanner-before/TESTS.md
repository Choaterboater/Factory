PASS

# TESTS: licence check in the scanner (idea #32), round 2

Sentinel, 2026-12-21. All commands were run from the worktree root `D:\factory\worktrees\internal-licence-check-scanner-before`.
`origin/main` is `5dad7fb` and the branch head is `d9f4bb9` (one commit, 07:53:27). GATES.md (PASS, 213 tests) ran at
07:54, after that commit, so it describes the current code.

This is a re-check after FIXES.md round 1. Round 1 failed on criterion 16 (code not committed), F1 (CC BY-SA text
classified `ok` because it mentions CC0) and F4 (harvest gate missed blocked repos cited by GitHub URL).
The acceptance tests `tests/test_licence_acceptance.py` were written by Sentinel and are unchanged since round 1
(mtime 07:48, before round-1 TESTS.md). Patch did not edit them. They are now committed on the branch.

## Summary

| # | Criterion | Result |
|---|---|---|
| 1 | unittest ≥ 167 tests, 0 fail; pytest passes | PASS: 213 tests OK (skipped=1); pytest 212 passed, 1 skipped |
| 2 | `factory/licence.py` stdlib only; `pyproject.toml` unchanged | PASS (`import re` only; pyproject not in the branch diff) |
| 3 | fixtures ≤ 40 lines, 7 cases with right verdicts | PASS |
| 4 | "Claude Martin" MIT → ok; awesome-list "Claude Code" CC BY-NC → ideas-only | PASS |
| 5 | MITNC block despite MIT grant | PASS |
| 6 | SPDX-only verdicts; NOASSERTION never ok | PASS |
| 7 | 25 NOASSERTION → exactly 20 fetches, 5 "not read yet", second scan fetches those 5 | PASS |
| 8 | 14-day cache; 15-day-old re-fetched; GPL-3.0 never fetched | PASS |
| 9 | fetch `None`/404 → review "not found", scan does not raise | PASS |
| 10 | `scout_job` F3 worked example | PASS |
| 11 | block `new` idea dismissed; built/held kept; research skips it | PASS |
| 12 | `harvest()` gate for `owner/repo` names | PASS (bare names and, after the fix, GitHub URLs) |
| 13 | `list --licence block`; CATALOG.md and HTML `Verdict` column | PASS |
| 14 | existing tests in `test_scanner.py`/`test_idea_research.py` unchanged | PASS (0 removed lines in `git diff origin/main...HEAD`) |
| 15 | branch diff touches only allowed files | PASS (see file list below) |
| 16 | `git status --short -- factory tests skills scripts` empty; code committed | PASS (empty; all code is in `d9f4bb9`) |
| F1 | ok needs a CC0 *core grant*, not a mention | PASS (fixed) |
| F4 | harvest gate catches a blocked repo cited by URL | PASS (fixed) |

No criterion is SKIPPED: everything runs locally with `urlopen`/`gh_get` stubbed.

## Evidence

```
$ git status --short -- factory tests skills scripts
(empty)

$ git diff --name-only origin/main...HEAD
factory/daemon.py  factory/licence.py  factory/scanner.py
projects/internal/licence-check-scanner-before/{.factory/project.json,FIXES.md,GATES.md,README.md,RESEARCH.md,REVIEW.md,SPEC.md,TESTS.md}
tests/fixtures/licences/*.txt (9)  tests/test_idea_research.py  tests/test_licence.py
tests/test_licence_acceptance.py  tests/test_scanner.py
# no registry.json, CATALOG.md, factory.db, factory/web, cli.py, hunt.py or skills/

$ python -m unittest discover -s tests
Ran 213 tests in 32.177s
OK (skipped=1)

$ python -m pytest tests -q
212 passed, 1 skipped, 18 subtests passed in 30.32s
```

### Mutation runs (both restored with `git checkout -- factory/licence.py`; worktree clean afterwards)

1. Remove the URL scan in `repo_refs` (`urls + REPO_TOKEN.findall` → `REPO_TOKEN.findall`):
   `test_f4_harvest_gate_catches_a_github_url_of_a_blocked_repo` and `test_blocked_repo_finds_github_urls` FAIL.
2. Restore the bare `\bCC0\b` grant and disable `COPYLEFT_TEXT`: `test_f1_cc_by_sa_text_mentioning_cc0_is_not_ok`
   plus 3 of Patch's `CopyleftAndCc0TextTest` tests FAIL.

### Full-text probe (GitHub `/licenses/<key>` bodies, 36 licences, classified as `NOASSERTION` + text)

No restrictive licence comes out `ok`. The key results:

```
cc0-1.0        ok          permissive   (CC0 grant)
cc-by-sa-4.0   ideas-only  copyleft     (ShareAlike)        # was ok in round 1
cc-by-4.0      review      unknown                          # was ok only because of the CC0 mention; review is safe
gpl-3.0 / agpl-3.0 / lgpl-* / mpl-2.0 / epl-2.0   ideas-only copyleft
mit / apache-2.0 / bsd-2/3 / isc / 0bsd / unlicense / bsl-1.0 / ncsa   ok
zlib, postgresql, wtfpl, ms-pl, upl-1.0, artistic-2.0   review   (no recognised grant; safe direction)
```

## Notes for the reviewer (not failures)

- `gpl-2.0` full text gets verdict `ideas-only` (right) but category `non-commercial`, because its section 3c says
  "noncommercial distribution" and the NC rule runs before `COPYLEFT_TEXT`. The verdict is what gates; only the label is off.
- `ofl-1.1` (fonts) gets `ok` through its MIT-style "Permission is hereby granted, free of charge" sentence. That is
  acceptable for a font licence but worth knowing.
- `cc-by-4.0` and `zlib` texts give `review` where their SPDX ids give `ok`. That errs on the safe side.
- Carried over from round 1: under the 20-fetch cap a stale `block` entry is reset to `review / "not read yet"`, which
  briefly lets `blocked_repo()` pass it. The spec asks for this; suggest keeping a previous `block`.
