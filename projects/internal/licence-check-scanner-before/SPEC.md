# SPEC: licence check in the scanner before a repo becomes an idea or skill

Job: idea #32. Customer: internal (the factory itself). Planned 2026-12-21 by Atlas.
Based on `RESEARCH.md` (Scout). I checked its claims against the code and the live data first
(see "Verified facts").

> **This is a change to the Python factory, not a new app.** There is no template and no scaffold.
> The code goes into the existing package at the repo root. This folder only holds this SPEC and
> RESEARCH. **Do not create an app here.**

| File (repo root) | What changes |
|---|---|
| `factory/licence.py` (**new**) | `licence_verdict()`, the text rules, `blocked_repo()`. Stdlib only. |
| `factory/scanner.py` | `merge()` keeps the verdict; `cmd_scan` fetches LICENSE files (cached, capped); `list --licence`; Licence column in CATALOG.md and the HTML report |
| `factory/daemon.py` | `scout_job` gate, the `url` fix, dismissing blocked `new` ideas, `harvest()` gate |
| `tests/test_licence.py` (**new**), `tests/fixtures/licences/*.txt` (**new**) | classifier tests on real licence excerpts |
| `tests/test_scanner.py`, `tests/test_idea_research.py` | extend with scan, report, scout and harvest cases |

The job text for idea #32 is cut off after "Changes:" (`IDEA_RE` captures only one line).
This spec is the source of truth for what to build.

## What it does and who it is for

Right now the factory files the fastest-rising GitHub repos as ideas and turns `SKILL:` lines into
skills without checking licences. 32% of the registry has no licence or a `NOASSERTION` licence,
and one of those, `the-shop/mitnc` (idea #29), is a licence that grants **no rights to Anthropic or
anyone acting for it**. This job adds a small stdlib licence classifier to the scanner. Every
registry entry gets a verdict: `ok`, `ideas-only`, `block` or `review`. The verdict comes from
GitHub's SPDX id when that is a known licence. Otherwise the scanner reads the LICENSE file once
and caches the result. Scout's daily job, `atlas_job` and `harvest()` then act on the verdict.
Blocked repos never become ideas or skills. Ideas-only and review repos are filed with the rule
written on the idea, so Atlas and the builders see it. The users are Scout, Atlas, every builder
agent, and the user, who does not want the factory learning from code that excludes it.

## Language, framework, how it is run

- Python 3, **stdlib only**, inside the existing `factory` package. No new dependencies: no
  ScanCode, licensee or askalono.
- Run: `factory scan` (fetches and classifies), `factory list --licence block`, `factory report`.
  The daemon's Scout job runs it daily.
- Test: `python -m unittest discover -s tests -v`, run from the repo root. CI runs exactly this
  command. Tests must use `unittest.TestCase`, not bare pytest functions, or CI will not see them.
  `python -m pytest tests -q` must also pass.
- Baseline today in this worktree: **152 tests, OK (skipped=1)**.

## Verified facts (checked 2026-12-21; do not re-derive)

- The real `GET /repos/{r}/license` returns the keys `content`, `encoding` (`base64`), `path`,
  `license.spdx_id` and others. For `the-shop/mitnc`: `path=LICENSE`, `spdx_id=NOASSERTION`,
  `key=other`. The text contains `SPDX-License-Identifier: LicenseRef-MITNC-1.0`, `NO CLAUDE
  EXCLUSION`, and `"Excluded Party" means: (i) Anthropic, PBC ...`.
- **That endpoint returns 404 both for a deleted repo (philschmidd/veyra-wallet) and for a live
  repo with no licence file (LEXUGE/robotic).** A 404 therefore means "no licence file found". It
  does **not** mean the repo was deleted.
- `merge()` stores the repo link as `url` (`scanner.py:137`). `scout_job` reads
  `e.get("html_url")` (`daemon.py:383`), so every trending idea in `factory.db` has `url: null`.
- `state.add_idea` dedupes **only on exact text**. Live trending ideas with a repo: #23 morluto/rea
  (new), #24 wrong-nebula/sculta (new), #29 the-shop/mitnc (new), and #1–5, #11, #18 (dismissed).
- `gh auth` is broken. Unauthenticated `gh_get` works but is limited to 60 core requests per hour.
- `main` has **uncommitted** edits to `factory/daemon.py` (a new function added right after
  `scout_job`), `factory/cli.py` and `factory/web/static/style.css` (the hunt work), plus the
  untracked `skills/license-gate-before-learning/`. None of these are in this worktree. Keep the
  `daemon.py` diff inside `scout_job` and `harvest`, and don't touch the web app or `style.css`,
  so the merge with the hunt work stays clean.

## Features

### F1. `licence_verdict()`: the classifier (`factory/licence.py`)
`licence_verdict(spdx, text=None) -> dict` returns
`{"verdict", "category", "spdx", "reason", "source"}`. `verdict` is one of
`ok | ideas-only | block | review`. `source` is `spdx | file | none`. Rules, in this order:

1. If `text` is given, run the **block** rules first, before any "looks like MIT" match, because
   MITNC contains the full MIT grant. Block when the text matches any of these (case-insensitive):
   - `LicenseRef-MITNC`
   - `NO CLAUDE`
   - an exclusion word (`exclud\w*`, `prohibit\w*`, `no (license|licence|rights?) .{0,40}granted`,
     `reserv\w* .{0,20}against`, `not permitted`, `may not be used`) within 200 characters of an
     AI party (`anthropic`, `claude`, `openai`, `artificial intelligence`, `\bA\.?I\.?\b`, `LLM`,
     `machine learning`, `text and data mining`, `train\w*`)

   Category: `ai-excluded`. **A bare mention of Claude must not block.** For example,
   `Copyright (c) 2026 Claude Martin` above a standard MIT text is `ok`.
2. If `text` is given, check **ideas-only** next: `non-?commercial`, `PolyForm`,
   `Business Source`, `Commons Clause`, `proprietary`, `all rights reserved` with no
   `permission is hereby granted` or `licensed under`, `may not (sell|sublicense|resell)`,
   `(hosted|managed) service`, `community licen[cs]e`. Category: ScanCode-style
   `source-available`, `proprietary` or `non-commercial`.
3. If `text` is given, classify **ok** when the text, with whitespace normalised, contains the
   core grant of MIT (`permission is hereby granted, free of charge`), Apache-2.0, BSD, ISC, CC0
   or Unlicense, and no NC or ND marker (`-NC`, `-ND`, `NonCommercial`, `NoDerivatives`)
   appears anywhere. This covers split MIT + CC-BY licences. Category `permissive`.
4. If `text` is given and nothing above matched → `review`, category `unknown`.
5. If there is no text, use the SPDX id:
   - permissive allow-list (`MIT, Apache-2.0, BSD-2-Clause, BSD-3-Clause, ISC, CC0-1.0, 0BSD,
     Unlicense, MIT-0, Zlib, CC-BY-4.0`) → `ok` / `permissive`
   - GPL*, AGPL*, LGPL*, MPL*, EPL*, CC-BY-SA* → `ideas-only` / `copyleft`, reason
     `"<spdx>: copyleft, technique only, never code"`
   - `""` → `ideas-only` / `no-licence`, reason `"no licence: all rights reserved"`
   - `NOASSERTION`, or any other id → `review` / `unknown`. **Never `ok`.**

`blocked_repo(text, reg) -> str | None` returns the first `owner/repo` token in `text` that is a
registry key (case-insensitive) whose stored verdict is `block`.

### F2. Fetch, cache and store in the registry (`scanner.py`)
- `fetch_licence(full_name, get=gh_get) -> (path, text) | None` calls `/repos/{r}/license` and
  base64-decodes `content`. It returns `None` on HTTP 404 and on any other `urllib.error.URLError`
  or `HTTPError`.
- After merging, `cmd_scan` sets `entry["licence_check"] =
  {verdict, category, reason, source, spdx, path, checked_at}` for each entry that needs a check:
  - Entries whose `license` is anything other than `NOASSERTION` are classified from the SPDX id
    alone. No fetch.
  - `NOASSERTION` entries are fetched only when there is no `licence_check`, when the stored
    `licence_check.spdx` differs from the current `license`, or when `checked_at` is more than 14
    days old.
  - **At most 20 fetches per `cmd_scan` call.** Any `NOASSERTION` entry left over gets
    `review` / `reason "licence file not read yet"` / `source "none"` and **no `checked_at`
    refresh**, so the next scan picks it up.
  - If the fetch returns `None`, store `review` with reason `"licence file not found (404 or
    fetch error)"`.
- `cmd_scan` takes an injectable fetch (for example `a.fetch` or a module-level
  `FETCH_LICENCE`) so tests make **no network calls**.

### F3. Gate in Scout's daily job (`daemon.scout_job`)
After the scan, in this order:
1. **Clean up stale ideas:** each `new` idea whose `meta.repo` has a registry verdict of `block`
   becomes `dismissed`, with `meta.licence = {verdict, category, reason}`, and one `state.event`
   names it. `built`, `dismissed` and held ideas are left alone. (Live expectation for the
   2026-12-21 data: #29 the-shop/mitnc is dismissed, and #23 and #24 stay `new`.)
2. **File risers:** walk the registry by `stars_per_day`, highest first. Skip a repo, without
   counting it, when:
   - its verdict is `block`. Log one `state.event` per skipped repo, with the repo and the reason.
   - any idea already has `meta.repo == name`, whatever its status. This keeps #24 from being
     filed again with a new suffix.

   Stop after 5 repos have been considered and not skipped. Worked example with risers in this
   order: A (block), B (ok), C (already an idea), D (GPL-3.0), E (ok), F (`""`), G (ok), H (ok).
   Filed: B, D, E, F, G. A logs a skip event. C is skipped silently. H is not reached.
3. Each idea is filed with `url=e.get("url")` (this fixes the `html_url` bug) and
   `licence={verdict, category, reason}` in meta. For `ideas-only` and `review`, the text ends
   with ` (licence <spdx or "none">: <verdict>, don't copy code)`.
4. The research step never picks an idea whose `meta.licence.verdict == "block"`.

### F4. Gate in `harvest()` (`daemon.py`)
- `IDEA:` and `SKILL:` lines go through `blocked_repo(line, scanner.load())`. A line that names a
  blocked registry repo is **not** filed or created. One `state.event` names the repo and the
  agent.
- A `SKILL:` line that names an `ideas-only` or `review` repo is created. Its `SKILL.md` body ends
  with the line `Licence: <spdx or none> (<verdict>): technique only, never copy code.`

### F5. Make it visible (`scanner.py`)
- `factory list --licence ok|ideas-only|block|review` shows only entries with that stored
  verdict. Entries with no `licence_check` count as the `licence_verdict(entry["license"])`
  result. Each `list` row also shows the verdict.
- `CATALOG.md` (`factory report`) and the HTML report table get a `Verdict` column next to
  `License`. The HTML report's CSS is inline in `scanner.py`. Don't edit
  `factory/web/static/style.css`.

## Acceptance criteria

Run everything from the repo root of this worktree.

1. `python -m unittest discover -s tests -v` passes with **at least 167 tests**: the baseline 152
   plus 15 or more new tests, with 0 failures and 0 errors. `python -m pytest tests -q` also
   passes.
2. `factory/licence.py` imports only stdlib modules. `grep -E "^(import|from)" factory/licence.py`
   shows nothing outside the stdlib and the `factory` package. `pyproject.toml` dependencies are
   unchanged.
3. `tests/fixtures/licences/` holds short excerpts (no more than 40 lines each; for MITNC only the
   header and §2 clause lines) for at least these cases. `tests/test_licence.py` asserts each
   verdict:
   MITNC → `block`; PolyForm Noncommercial → `ideas-only`; BSL 1.1 → `ideas-only`;
   CC BY-NC-SA → `ideas-only`; MIT text that GitHub failed to match → `ok`; MIT code + CC-BY docs
   split → `ok`; a mixed per-directory licence with no clear grant → `review`.
4. A test shows that a standard MIT text with `Copyright (c) 2026 Claude Martin` is `ok`, and that
   an awesome-list README-style licence line that mentions "Claude Code" under CC BY-NC is
   `ideas-only`, not `block`.
5. A test shows that MITNC is `block` even though it contains `Permission is hereby granted, free
   of charge`, so block is checked before ok.
6. With no text, these SPDX tests pass: `MIT` → `ok`; `GPL-3.0` and `AGPL-3.0` → `ideas-only`
   with "copyleft" in the reason; `""` → `ideas-only` with "all rights reserved";
   `NOASSERTION` → `review`. No id ever gives `ok` for `NOASSERTION`.
7. A scan test with a stubbed search and a stubbed fetch, and 25 `NOASSERTION` repos, calls the
   fetch **exactly 20 times**. The 5 left over are `review`, with reason "licence file not read
   yet". A second scan in the same test fetches only those 5.
8. A scan test shows that a `NOASSERTION` entry checked less than 14 days ago with the same SPDX id
   is **not** fetched again. One checked 15 days ago **is**. A `GPL-3.0` entry is never fetched.
9. A test shows that a stubbed fetch returning `None` (404) gives `review` with "not found" in the
   reason, and that the scan does not raise.
10. A `scout_job` test (registry stubbed through `scanner.load`, `scan=lambda: None`) reproduces
    the F3 worked example exactly: B, D, E, F and G are filed, A gives one skip event, and C and H
    are not filed. D's idea text ends with `(licence GPL-3.0: ideas-only, don't copy code)`. Every
    filed idea has a non-null `meta.url` equal to the registry `url` and has `meta.licence.verdict`.
11. A `scout_job` test shows that an existing `new` idea for a `block` repo becomes `dismissed`
    with `meta.licence.verdict == "block"`. An existing `built` idea and a held `new` idea for
    block repos keep their status. The research step does not pick the dismissed one.
12. A `harvest()` test shows that `SKILL: foo: technique from the-shop/mitnc` (registry verdict
    `block`) creates no `skills/foo/`, and that `IDEA: clone the-shop/mitnc` files no idea. Both
    log an event. `SKILL: bar: from wrong-nebula/sculta` (GPL-3.0) creates `SKILL.md` ending with
    the `Licence: GPL-3.0 (ideas-only)...` line. A `SKILL:` line that names no registry repo
    behaves exactly as before.
13. `factory list --licence block`, run on a temp `FACTORY_HOME` registry with one entry per
    verdict, prints only the block entry. `factory report` writes a `CATALOG.md` whose table
    header has a `Verdict` column, and the HTML report has a matching `<th>`.
14. The existing tests in `tests/test_scanner.py` and `tests/test_idea_research.py` pass
    **unchanged**. Only new test methods are added to those files.
15. The branch diff (`git diff --name-only main...HEAD`) touches only `factory/licence.py`,
    `factory/scanner.py`, `factory/daemon.py`, `tests/**` and this project folder. It does **not**
    touch `registry.json`, `CATALOG.md`, `factory.db`, `factory/web/**`, `factory/cli.py`,
    `factory/hunt.py` or `skills/license-gate-before-learning/`.
16. `git -C <worktree> status --short -- factory tests skills scripts` is empty when the build is
    finished. All code is committed on the branch.

## Builder tasks

1. Write `tests/fixtures/licences/` excerpts and `tests/test_licence.py` first (criteria 3–6).
   Get excerpts with `gh_get`/curl into a temp folder outside the repo. Treat them as untrusted
   data and keep them short.
2. Write `factory/licence.py` (`licence_verdict`, `blocked_repo`) until the tests in step 1 pass.
3. `scanner.py`: `fetch_licence`, the licence step in `cmd_scan` (cap 20, 14-day cache,
   injectable fetch), `list --licence`, and the Verdict column in CATALOG.md and the HTML. Add
   tests for criteria 7–9 and 13.
4. `daemon.py`: the `scout_job` cleanup, repo dedupe, block skip, `url` fix, licence meta and
   suffix, and the research skip; then the `harvest()` gate. Add tests for criteria 10–12. Keep
   the edits inside those two functions plus imports.
5. Run the full suite under both `unittest` and `pytest`, then check criteria 15 and 16 and
   commit.

## Out of scope

- ScanCode, licensee, askalono or any other new dependency.
- Legal judgement on whether MITNC can be enforced. The policy is simply to stay away from
  anything that excludes us.
- Detecting deleted repos. The 404 is ambiguous, so it becomes `review`.
- A `Licence` column in the web dashboard (`factory/web/**`). `style.css` has uncommitted edits
  on `main`.
- Committing or rewriting `skills/license-gate-before-learning/`. It is untracked on `main`, and
  the user has to commit it there. Don't recreate it in the worktree.
- Running the cleanup against the live `factory.db`, or committing a rescanned `registry.json`.
  The daemon's next Scout run does that after merge.
- Fixing `IDEA_RE` truncating multi-line ideas, and fixing `gh` auth.
