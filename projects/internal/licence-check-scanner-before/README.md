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
2. **ideas-only**: non-commercial, PolyForm, Business Source, Commons Clause, hosted or managed service, community licence, proprietary, or "all rights reserved" with no grant.
3. **ok**: a core MIT, Apache-2.0, BSD, ISC, CC0 or Unlicense grant, as long as there's no NC or ND marker.
4. Anything else is **review**.

With no text, the SPDX id decides:

- The permissive allow-list gives **ok**.
- GPL, AGPL, LGPL, MPL, EPL and CC-BY-SA give **ideas-only** (copyleft).
- An empty id gives **ideas-only** (no licence, so all rights reserved).
- NC, ND, PolyForm, BUSL, SSPL and Elastic ids give **ideas-only**.
- `NOASSERTION` and any other id give **review**. They never give `ok`.

`factory scan` reads the LICENSE file only for `NOASSERTION` entries:

- It reads at most **20 files per scan**, fastest risers first.
- Results are cached for 14 days and fetched again when the SPDX id changes.
- Entries left over when the cap is hit get `review` / "licence file not read yet" and no `checked_at`, so the next scan picks them up.
- A 404 or fetch error gives `review` / "licence file not found". GitHub returns 404 for deleted repos and for live repos with no licence file alike.

## Run

From the repo root (`D:\factory` once merged):

```powershell
factory scan                          # scan, then classify; prints "licences: N licence file(s) read"
factory list --licence block          # only blocked repos (also: ok | ideas-only | review)
factory list                          # every row now shows its verdict
factory report                        # CATALOG.md with a Verdict column
```

Scout's daily cron job (`factory daemon`) runs the gate automatically.

## Test

From the repo root:

```powershell
python -m unittest discover -s tests -v
python -m pytest tests -q
```

`.factory/project.json` runs both as the factory's test gate (it changes to the repo root first).
Result on 2026-12-21: **188 tests, OK (skipped=1)**. The baseline was 152.

## Notes for the next step (review / ship)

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
