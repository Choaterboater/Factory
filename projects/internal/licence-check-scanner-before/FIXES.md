# FIXES: licence check in the scanner (round 1)

Patch, 2026-12-21. Fixes the problems in TESTS.md (criterion 16, F1, F4) and REVIEW.md (problems 1-3).
GATES.md was PASS. There is no SECURITY.md. Nothing under `## Later` was touched.

## 1. Code not committed (TESTS 16, REVIEW 1)

`Pipeline.ship()` stages only the project folder and `.github/workflows`, so the factory code would have been left
out of the PR. I committed `factory/licence.py`, `factory/scanner.py`, `factory/daemon.py`, `tests/test_licence.py`,
`tests/test_licence_acceptance.py`, `tests/fixtures/licences/`, `tests/test_scanner.py` and
`tests/test_idea_research.py` on branch `factory/internal-licence-check-scanner-before`. I also corrected the README's
"Notes for the next step", which said the shipper commits.

## 2. A CC BY-SA text was classified `ok` because it mentions CC0 (TESTS F1, REVIEW 2)

Root cause: `GRANTS` matched a bare `\bCC0\b`, and every CC 4.0 licence names "the CC0 Public Domain Dedication".

- CC0 now needs its own legal code: `CC0 1.0 Universal` followed by `waive…` or `dedicat…`. I dropped the bare
  `creative commons zero` alternative for the same reason.
- I added a copyleft text rule, `COPYLEFT_TEXT` (`ShareAlike`, `BY-SA`, `GNU (Affero |Lesser )?General Public
  License`, `Mozilla/Eclipse Public License`). It returns `ideas-only` / `copyleft`. It runs after the NC and
  source-available rules, so CC BY-NC-SA stays `non-commercial`. It runs before `proprietary`, so the GPL's full text
  (which uses that word) now gets category `copyleft` instead of `proprietary`.

Regression tests are in `tests/test_licence.py` `CopyleftAndCc0TextTest`. They check that the real CC0 grant is `ok`,
that a bare CC0 mention gives `review`, that CC BY-SA gives `ideas-only/copyleft`, and that the GPL text gives
`copyleft`. Sentinel's `F1CopyleftTextProbe` now passes. The failure on the old code is logged in TESTS.md.

## 3. The harvest gate missed a blocked repo cited by its GitHub URL (TESTS F4, REVIEW 3)

Root cause: the lookbehind in `REPO_TOKEN` makes `https://github.com/the-shop/mitnc` tokenise as `github.com/the-shop`.

`repo_refs()` now scans `github\.com/<owner>/<repo>` first, stripping a trailing `.git`, `/` or `.`. It then runs the
existing token scan, and both are looked up in the registry keys case-insensitively.

The regression test is `BlockedRepoTest.test_blocked_repo_finds_github_urls`. It covers plain URLs, URLs with a
trailing dot, markdown links, `.git` and `/blob/...` URLs, and mixed case. It also checks that `the-shop/mitnc-fork`
does not match. Sentinel's `test_f4_harvest_gate_catches_a_github_url_of_a_blocked_repo` now passes.

## Test run

```
$ python -m unittest discover -s tests
Ran 213 tests in 28.178s
OK (skipped=1)

$ python -m pytest tests -q
212 passed, 1 skipped, 18 subtests passed in 30.31s
```
