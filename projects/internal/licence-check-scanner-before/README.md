# Licence check in the scanner (idea #32)

The scout now classifies every registry repo's licence before the repo can become an idea or a skill.
This is a change to the `factory` package at the repo root. This folder only holds the SPEC, the research,
this README and the gate config.

| File (repo root) | What it does |
|---|---|
| `factory/licence.py` (new) | `licence_verdict(spdx, text=None)` gives `ok`, `ideas-only`, `block` or `review`. Also `blocked_repo()`, `repo_refs()` and `entry_check()`. Stdlib only. |
| `factory/scanner.py` | `fetch_licence()` (`GET /repos/{r}/license`, base64). `check_licences()` runs after every `factory scan`, which also adds `list --licence` and a `Verdict` column in CATALOG.md and the HTML dashboard |
| `factory/daemon.py` | `scout_job`: dismisses `new` ideas for blocked repos, skips blocked risers, dedupes on `meta.repo`, fixes `url`, and stores `meta.licence` plus a "don't copy code" suffix. `harvest()`: drops `IDEA:`/`SKILL:` lines that name blocked repos, and adds a "technique only" licence line to skills from ideas-only and review repos |
| `tests/test_licence.py`, `tests/fixtures/licences/*.txt` (new) | Classifier tests on short real-world licence excerpts |
| `tests/test_scanner.py`, `tests/test_idea_research.py` | New `LicenceScanTest` and `LicenceGateTest` classes. Existing tests are unchanged |

## How the verdict is decided

With a licence text, the rules run in this order:

1. **block**: `LicenseRef-MITNC`, `NO CLAUDE`, or an exclusion word (excluded, prohibited, "no licence … granted", reserved … against, not permitted, may not be used) within 200 characters of an AI party (Anthropic, Claude, OpenAI, AI, LLM, machine learning, text and data mining, train…). Simply mentioning Claude doesn't block.
2. **ideas-only**, checked in this order: non-commercial; source-available (PolyForm, Business Source, Commons Clause, "may not sell/sublicense", hosted or managed service, community licence); copyleft (ShareAlike, BY-SA, GNU GPL/AGPL/LGPL, Mozilla or Eclipse Public License); proprietary, or "all rights reserved" with no grant.
3. **ok**: a core MIT, Apache-2.0, BSD, ISC, CC0 or Unlicense grant, as long as there's no NC or ND marker. CC0 counts only as its own legal code ("CC0 1.0 Universal" plus waive/dedicate wording), because every CC 4.0 licence mentions CC0.
4. Anything else is **review**.

With no text, the SPDX id decides:

- The permissive allow-list (MIT, MIT-0, Apache-2.0, BSD-2/3-Clause, 0BSD, ISC, CC0-1.0, Unlicense, Zlib, CC-BY-4.0) gives **ok**.
- GPL, AGPL, LGPL, MPL, EPL and CC-BY-SA give **ideas-only** (copyleft).
- An empty id gives **ideas-only** (no licence, so all rights reserved).
- NC, ND, PolyForm, BUSL, SSPL and Elastic ids give **ideas-only**.
- `NOASSERTION` and any other id give **review**. They never give `ok`.

`factory scan` reads the LICENSE file only for `NOASSERTION` entries:

- It reads at most **20 files per scan**, fastest risers first.
- Results are cached for 14 days and fetched again when the SPDX id changes.
- Entries left over when the cap is hit get `review` / "licence file not read yet" and no `checked_at`, so the next scan picks them up.
- A 404 or fetch error gives `review` / "licence file not found". GitHub returns 404 for deleted repos and for live repos with no licence file alike.

## Install

Nothing new to install: `factory/licence.py` uses only the standard library and `pyproject.toml` is unchanged.
From the repo root, an existing `pip install -e .` already provides the `factory` command
(`python -m factory ...` works the same without it).

## Run

From the repo root (`D:\factory` once merged):

```powershell
factory scan                          # scan, then classify; prints "licences: N licence file(s) read"
factory list --licence block          # only blocked repos (also: ok | ideas-only | review)
factory list                          # every row now shows its verdict
factory report                        # CATALOG.md with a Verdict column
```

Scout's daily cron job (`factory daemon`) runs the gate automatically.

Until the first `factory scan` after merge, `registry.json` has no stored licence checks, so verdicts come from SPDX
ids alone and nothing can be `block`. Checked on 2026-12-21 (read-only; `registry.json` hash unchanged):
`factory list --licence block` prints nothing, and `factory list --licence review` lists 58 repos, including
`the-shop/mitnc` (NOASSERTION). The next scan reads its LICENSE file and moves it to `block`.

## Test

From the repo root (Python 3.14.0 at `C:\Python314\python` was used):

```powershell
python -m unittest discover -s tests                        # full suite
python -m pytest tests -q                                   # same suite under pytest
python -m unittest discover -s tests -p "test_licence*.py"  # only the licence tests (Patch's + Sentinel's acceptance tests)
```

`.factory/project.json` runs the first two as the factory's test gate (it changes to the repo root first).

Herald's re-run on 2026-12-21 (after the final fix commit `d9f4bb9`):

- unittest: **213 tests, OK (skipped=1)**
- pytest: **212 passed, 1 skipped, 18 subtests passed**
- licence tests only: **48 tests, OK**

The baseline before this change was 152 tests. The builder's earlier figure of 188 predates Sentinel's acceptance
tests (`tests/test_licence_acceptance.py`) and the round-1 fix tests. The one skip is
`tests/test_templates.py:129` ("temp dir is inside a git repository on this machine"), an existing test unrelated to
this change.

## What testing and review found

**TESTS.md (Sentinel, round 2): PASS.** All 16 acceptance criteria and the two extra findings (F1, F4) pass, with
nothing skipped; GitHub calls are stubbed. Two mutation runs (removing the URL scan in `repo_refs`, restoring the bare
CC0 grant) make the matching tests fail, so the tests do guard the fixes. A probe of 36 full licence texts from
GitHub found no restrictive licence classified `ok`.

**REVIEW.md (Sentinel, re-check): PASS.** The three round-1 problems are fixed (see FIXES.md):

1. The code was not committed. It is now in `d9f4bb9`.
2. A CC BY-SA text came out `ok` because CC 4.0 licences mention CC0. CC0 now needs its own legal code, and a new
   copyleft text rule gives CC BY-SA and GPL texts `ideas-only` / `copyleft`.
3. The harvest gate missed blocked repos cited as GitHub URLs. `repo_refs()` now scans `github.com/<owner>/<repo>`
   too, without prefix false positives (`the-shop/mitnc-fork` is not blocked).

**Known limits (not fixed; all err on the safe side):**

- Full CC BY 4.0, Zlib, PostgreSQL, WTFPL, MS-PL, UPL and Artistic-2.0 texts give `review` (no grant pattern), even
  though their SPDX ids give `ok`. A person reads them.
- A LICENSE that dual-licenses MIT and GPL gets `ideas-only` / `copyleft`, because the copyleft rule runs before
  the grants.
- The GPL-2.0 full text gets the right verdict (`ideas-only`) but category `non-commercial`, because of its
  "noncommercial distribution" clause. Only the label is off.
- OFL-1.1 (fonts) gets `ok` through its MIT-style permission sentence.
- When the 20-fetch cap is hit, a stale `block` entry is reset to `review` / "not read yet" until the next scan, so
  `blocked_repo()` briefly lets it through. The spec asks for this; keeping the previous `block` is suggested.

## Notes for the next step (ship)

- The code is committed on branch `factory/internal-licence-check-scanner-before` (the fix step did it: the
  shipper only stages this project folder and `.github/workflows`, so it would have left the code out). Committed:
  `factory/licence.py`, `factory/scanner.py`, `factory/daemon.py`, `tests/test_licence.py`,
  `tests/test_licence_acceptance.py`, `tests/fixtures/licences/`, `tests/test_scanner.py` and
  `tests/test_idea_research.py`. `git status --short -- factory tests skills scripts` is empty.
- `registry.json`, `CATALOG.md`, `factory.db`, `factory/web/**`, `factory/cli.py` and `style.css` are untouched.
  The `daemon.py` diff stays inside `scout_job`, `harvest` and the import line.
- A live check against GitHub (read-only, nothing written) classified the real `the-shop/mitnc`
  LICENSE as `block`. It also caught a second "NO CLAUDE" repo, `alesha-pro/llm.asm`, which the daemon's next Scout run
  will mark `block`. With SPDX ids alone, the current registry splits into 295 ok, 219 ideas-only and 62 review.
- Old trending ideas in `factory.db` keep `url: null`. The fix applies to newly filed ideas only, and live data is
  not touched (out of scope).
