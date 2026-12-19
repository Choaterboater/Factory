# spam-filter-into-scanner

The `trending-spam-filter` checklist, built into the factory's repo scanner as code. Every registry row
gets a `spam_score` and `spam_reasons`. Flagged rows (score ≥ 2) are hidden from `factory list`,
skipped by `factory build`, left out of CATALOG.md and never filed by Scout's trending queue.

Customer: **internal** · Template: `api-fastapi` · Spec: [SPEC.md](SPEC.md) · Research: [RESEARCH.md](RESEARCH.md)

## Where the code lives

The feature lives in the **factory itself** at the repo root, not in this folder. It is stdlib-only:

| File | What changed |
|------|--------------|
| `factory/scanner.py` | `SPAM_*` constants, `spam_check()` (pure), `spam_clusters()`, `dup_descriptions()`, `score_registry()`, `flagged()`; `trending()` only drops forks/archived/`.github`; `merge()` stores `size_kb`, `homepage` and (when the API sends it) `forks`; `scan`/`add`/`list`/`build` score the registry; `list --spam/--all`; `build --include-spam`; `report()` hides flagged rows |
| `factory/daemon.py` | `scout_job(..., today=None)`: daily window, spam filter, dedupe by `meta.repo`, `url` fix, "Scout skipped N spam-flagged repo(s)" event |
| `tests/test_scanner.py` (root) | the two `trending()` tests rewritten for store-don't-drop |
| `skills/trending-spam-filter/SKILL.md` | §1 points at `factory list --spam`; the checklist keeps only the deep checks |

**This folder** holds the acceptance tests (pytest) and the fixture they share:

```
tests/conftest.py                    # repo root on sys.path, temp FACTORY_HOME per test, expected scores
tests/fixtures/registry_sample.json  # 19 real registry rows (+ size_kb for anomalyco/blood, LaurieWired/GhidraMCP)
tests/test_spam_score.py             # AC 3-8: scores, weights/order, purity, clusters, tiny-size, keyword traps,
                                     #   plus 5 boundary tests (flag at exactly 2, cluster of exactly 3, velocity, ...)
tests/test_scanner_spam_cli.py       # AC 9-15, 19-21: trending, merge, scan, list, build, report, stdlib-only
tests/test_scout_queue.py            # AC 16-18: Scout's queue
tests/fixtures/registry_wave.json    # Part 2: 21 real rows (2026-12-18 HTML wave, waifu family, Lossless-Scaling,
                                     #   look-alikes that must stay clean) + forks/size_kb measured 2026-12-19
tests/test_wave.py                   # Part 2 AC 4-15: band clusters, dup-description, no-forks, merge, Scout, list
tests/test_wave_sentinel.py          # Part 2, Sentinel: 31 boundary/case-folding/reference-model tests
tests/test_api.py                    # the template's FastAPI tests (unchanged; nothing serves spam scores over HTTP)
```

## Rules

| Reason | Weight | Fires when |
|---|---:|---|
| `owner-year` | 1 | owner name ends in 19xx/20xx |
| `no-language` | 1 | GitHub detected no language |
| `velocity` | 1 | more than 1000 stars/day |
| `free-api` | 1 | "free (ai/llm) api" in name or description |
| `banner-readme` | 2 | description is raw `<p align=` / `<img src=` HTML |
| `enhanced-fork` | 2 | repo name ends in "Enhanced", or the description says "unofficial/community fork of" |
| `tiny-size` | 2 | `size_kb` < 50 with more than 1000 stars |
| `same-day-cluster` | 2 | ≥ 3 rows from ≥ 3 owners, created the same day with the same language (none counts as one language), whose stars stay within 2 % + 1 of the run's lowest, which is ≥ 50 |
| `unsafe-keyword` | 3 | jailbreak / uncensor / refusal / abliterat / nsfw / 破甲 |
| `crypto-bait` | 3 | seed phrase, private key, crypto wallet, miner, sniper bot, … |
| `legacy-bait` | 3 | the old `scanner.spammy()` rules (cheats, trainers, download pages, …) |
| `dup-description` | 2 | the first 60 chars of the description (lowercased, whitespace collapsed, ≥ 40 long) are shared by ≥ 2 owners |
| `no-forks` | 1 | `forks` is stored, ≥ 100 stars, and under 1 % of the stars are forks |
| `tiny-no-forks` | 2 | `no-forks` and `size_kb` < 50 |

**Stale rows.** `forks` and `size_kb` only arrive when a scan's search results refresh a row. Rows that have left
the search window keep being scored without them, so `tiny-size`, `no-forks` and `tiny-no-forks` stay silent for
them. Nothing backfills them with per-row `gh api` calls (anonymous calls are limited to 60/h).

## Install, lint, test (run from this folder)

```sh
python -m venv .venv && . .venv/bin/activate   # Windows: .venv\Scripts\activate
python -m pip install -e ".[dev]"
python -m ruff check .
python -m pytest -q
```

The root suite must stay green as well. Run it from the repo root (`../../..`):

```sh
python -m unittest discover -s tests
```

## Use it

From the repo root (or anywhere `factory` is installed; `python -m factory ...` works the same from the repo root):

```sh
factory scan                 # stores and scores; bait is kept but flagged
factory list                 # clean rows only; last line says how many are hidden
factory list --spam          # only flagged rows, each with "[spam: reason,...]"
factory list --all           # everything
factory build --include-spam # also clone/build flagged rows (default: "skip   name (spam N: ...)")
```

## Template app

The FastAPI scaffold from the template is kept so the factory's gates keep working:
`python -m uvicorn spam_filter_into_scanner.main:app --reload --port 8000` (`/health`, `/items`).

## Results (2026-12-19)

**Part 2, re-run by Herald after the README edit:**

| Command | Where | Result |
|---|---|---|
| `python -m ruff check .` (.venv) | this folder | `All checks passed!` |
| `python -m pytest -q` (.venv) | this folder | `119 passed, 1 warning` (Starlette/httpx deprecation from the template) |
| `python -m unittest discover -s tests` (system Python) | repo root | `Ran 152 tests … OK (skipped=1)` (about 25 s) |

**What TESTS.md found (Part 2).** All 16 Part 2 acceptance criteria pass, none skipped. Every row of
`registry_wave.json` matches the live registry field by field. A reference model of the three new rules, written from
the spec alone, agrees with `factory/scanner.py` on 5,000 random registries. A mutation run planted 14 bugs; the
builder's `test_wave.py` missed 3 (dropped `.lower()` on cluster owners and on dup owners, and `forks_count: 0`
being dropped, which is the wave's own signature). Sentinel's `test_wave_sentinel.py` catches all 14.
On a temp copy of the live registry, 136 of 530 rows are flagged, including all 14 HTML 133★ rows from 2026-12-18.

**What REVIEW.md found (Part 2).** Nothing to fix; the code follows the spec step by step. Known limits, both
reproduced against the code:

- `merge()` raises `TypeError` if an API object has `"forks_count": null` (`int(repo["forks_count"])`,
  `factory/scanner.py:257`). GitHub always sends an integer, so this only matters if another source feeds `merge()`.
- `merge()` stores `size_kb=0` when an API object has no `size` (`factory/scanner.py:252`). A test mock with
  `forks_count: 0`, 150★ and no `size` scores `(4, ['no-language', 'no-forks', 'tiny-no-forks'])`. Real search
  results always include `size`; when writing mocks, always set `size`.
- A `shared-homepage` rule is the next candidate once live rows carry `homepage` (out of scope here).

**Part 2 (HTML star-farm wave), run by Bolt:** `ruff` clean, `pytest` `88 passed`, root suite
`Ran 152 tests … OK (skipped=1)`. On a read-only copy of the live registry, 136 of 530 rows are flagged (110 before).
All 14 rows of the 2026-12-18 HTML wave are flagged, and `morluto/rea` 1, `LaurieWired/GhidraMCP` 0,
`huami1314/Facet` 0 and `anomalyco/tear` 0 are unchanged.

**Part 1**, re-run by Herald after the README edit:

| Command | Where | Result |
|---|---|---|
| `python -m ruff check .` (.venv) | this folder | `All checks passed!` |
| `python -m pytest -q` (.venv) | this folder | `53 passed, 1 warning` (Starlette/httpx deprecation from the template) |
| `python -m unittest discover -s tests` (system Python) | repo root | `Ran 152 tests … OK (skipped=1)` |

Run the root suite with the interpreter the factory uses, not this folder's `.venv`: that venv lacks `jinja2`, so
`test_collab` and `test_flash` fail to import there. That comes from the environment, not from this change.

**What TESTS.md found.** All 21 acceptance criteria pass. On a copy of the live registry, `factory list` hides
103 of 505 rows, matching SPEC's measurement. A mutation run planted 16 bugs in `factory/`; 5 slipped through
at first because the fixture had no row scoring exactly 2 and no cluster of exactly 3. Sentinel added 5 boundary
tests, and all 16 are now caught.

**What REVIEW.md found.** Nothing to fix. Known limits, checked against the code:

- `factory report` uses the stored scores and does not re-score (`cmd_report`, `factory/scanner.py:476`). After a
  rule change, run `factory list` (or `scan`/`build`) before `factory report` so CATALOG.md uses the new rules.
- `refusal` is an `unsafe-keyword` (weight 3, `factory/scanner.py:121`), so a legitimate "LLM refusal evaluation"
  repo is flagged on its own. Check `factory list --spam` for such rows and use `--include-spam` to build one.
- In `factory build`, the `--max-mb` size skip still counts toward `--max` (unchanged behaviour); only the spam skip
  is exempt.
- Scout's skip event is logged with `agent=a.slug`, while the scan-failure event uses `agent="scout"`
  (`factory/daemon.py:394-396`). Same agent in practice, but filter on both when searching events.
- The `factory serve` dashboard has no spam column or filter (out of scope per SPEC).
