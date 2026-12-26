# RESEARCH: registry-audit `star-pack` check

Scout, 2026-12-26. This replaces the 2026-12-25 research for the first build. That build's findings
(chained 5 s grouping, 17 groups / 61 repos) are still covered by its tests and are not repeated here.
**Read "Blockers for the build step" first.**

## Blockers for the build step

1. **Acceptance only holds on the daemon's registry, not on the worktree's.** I checked both files
   (two-writer check):

   | file | rows | groups of ≥5 | repos |
   |---|---|---|---|
   | `D:/factory/registry.json` (daemon, modified at 07:00 today, uncommitted) | **719** | **9** | **102** |
   | worktree `registry.json` (committed daily scan) | 680 | 7 | 62 |
   | `tests/fixtures/registry_2026-12-25.json` | 691 | 8 | 89 |

   The 9 / 102 / 133★@12-26 / 256★@12-21 numbers come only from the 719-row file. The existing
   acceptance test (`test_ac2_test_count_and_no_live_registry`) **forbids `D:/` paths and
   `registry.json"` strings in tests**. So copy the 719-row file into a new fixture,
   `tests/fixtures/registry_2026-12-26.json` (about 676 KB; keep its JSON as is), and assert against that
   fixture. Don't read the live file from tests.
2. **Don't break the existing exact-output tests.** `test_core.py:147` asserts
   `len(format_text(report).splitlines()) == 1 + 17 + 4`. `test_acceptance.py` asserts
   `r["summary"] == SAMPLE_SUMMARY`, and several tests assert the header line exactly. The
   12-25 snapshot already holds 8 star packs, so if `audit()`/`format_text()` start emitting them, those
   tests fail. **Recommended shape:** a separate pure function `star_packs(reg, min_group=5) -> dict` and
   `format_star_packs(...) -> str` in `core.py`. `_cmd_check` puts them together: text prints the existing
   block unchanged, then the star-pack block, and JSON adds a top-level `"star_packs"` key. `summary`
   stays unchanged. Then every existing test passes untouched.
3. **`size_mb` is an int on all 719 rows** (`size_kb` exists on 0 rows), so `size_mb <= 1` means 0 or 1 MB.
   All of `first_seen`, `stars` and `size_mb` are present on 719/719 rows. Still handle a missing or
   non-int value (see rec. 2), but there's no coverage gap to worry about today.
4. **The 80 % boundary is hit by real data.** `2026-12-09 / 6★` has 5 repos, 4 of them ≤1 MB: exactly 80 %,
   so it's `strong`. Use integer math (`small * 5 >= size * 4`), not `small / size >= 0.8`, so a float
   rounding never flips it.

## research/ was empty, so the evidence is a measurement of the registry

`research/SOURCES.md`: Reddit and Bluesky failed with 403, HN, GitHub and Stack Overflow returned 0 items,
and X and Firecrawl were skipped. The topic line, "add equal stars check registry audit", is an internal
job title, so no public discussion was going to match it. That's the sixth empty folder from the query
builder. I ran one web search for prior art (below) and measured the registry with a scratch script
(not committed).

## Who wants this and why

- **Scout / the daily scan.** Trending candidates become ideas and skills. A bought star pack makes a
  1 MB template repo look like a 256★-a-day tool. Today's 13 repos at 133★ (first seen 2026-12-26) are
  **invisible to every existing check**: none of them appear in the 5-second-gap output, because they
  were created over 15 hours (`2026-12-25T00:29:41Z` to `15:41:03Z`). The 26 at 256★ were created over
  2 h 41 min, and the 14 at 133★ on 12-19 over almost 4 h. Chained 5 s grouping can't see packs like that.
- **Atlas / whoever filters ideas.** They need a machine-readable list (`--json`) of repos to drop or
  down-rank before an idea is filed.
- **The scanner (pending #26, `factory/scanner.py` on `factory/spam-filter-into-scanner`).** I grepped
  its `spammy`, `spam_check` and `spam_clusters`: **it has no equal-stars rule**. So this check is new
  coverage, not a duplicate, and could be ported there later.

## What the data shows (719-row registry, `min_group=5`)

| first_seen | stars | repos | ≤1 MB | owners | confidence |
|---|---|---|---|---|---|
| 2026-12-21 | 256 | 26 | 26 | 26 | strong |
| 2026-12-07 | 112 | 14 | 14 | 14 | strong |
| 2026-12-19 | 133 | 14 | 14 | 14 | strong |
| 2026-12-26 | 133 | 13 | 13 | 13 | strong |
| 2026-12-09 | 1 | 12 | 4 | 12 | weak |
| 2026-12-06 | 112 | 8 | 8 | 8 | strong |
| 2026-12-04 | 209 | 5 | 5 | 5 | strong |
| 2026-12-09 | 6 | 5 | 4 | 5 | strong (exactly 80 %) |
| 2026-12-23 | 513 | 5 | 5 | 5 | strong |

That's **9 groups, 102 repos, 8 strong and 1 weak**. Every group has one repo per owner, so the check
can't be explained by one prolific author.

- **Overlap with the existing check:** only 15 of the 102 also appear in a 5 s group. 87 are new findings,
  and 46 repos in 5 s groups aren't star packs. The two checks complement each other, so neither replaces
  the other.
- **The `weak` group is the honest false-positive case.** `2026-12-09 / 1★` was the scanner's first big
  day (119 rows first seen). Twelve repos with 1 star is normal for a seed scan, and 8 of them are over
  1 MB. That's why `weak` must be reported but clearly marked as weaker.
- **Sensitivity:** `min_group=4` gives 15 groups / 126 repos, `3` gives 21 / 144, and `6` gives
  6 / 87. The default of 5 matches the job and the `equal-stars-bucket-check` skill.
- Same-date packs reuse round star counts across days (112★ on 12-06 and 12-07, 133★ on 12-19 and
  12-26). That fits a seller with fixed pack sizes. This is evidence the grouping is right, **not** a
  reason to merge days: the job says same stars on different days must not be flagged.

## Existing tools and prior art

| tool | what it does | weakness for us |
|---|---|---|
| **StarScout** (CMU, He, Kästner et al., [arXiv 2412.13459 v2](https://arxiv.org/html/2412.13459v2), [CMU news](https://www.cs.cmu.edu/news/2025/fake-github-stars)) | Finds "lockstep" (many accounts starring the same repos in a short window) and "low-activity" stargazers across GH Archive. Reports 6.0 M suspected fake stars in 18,617 repos, with a 2024 spike. | Needs per-stargazer event data (GH Archive / BigQuery). We only have one star count per repo and 60 unauthenticated API calls an hour. |
| **starsift** ([PyPI](https://pypi.org/project/starsift)) | Lockstep check on a single repo's stargazers. | Per repo, needs API calls for each stargazer page, and I found no independent validation. |
| **Our scanner #26** (`spam_clusters`) | `created_at` 5 s clusters, description duplicates. | Misses packs created minutes or hours apart (measured above), and is unmerged. |
| **registry-audit `check`** (this project) | Chained 5 s farm/transfer/rename groups. | Same blind spot: 0 of the 13 repos at 133★ today. |

Our angle is that StarScout's lockstep idea, reduced to the only data we store, becomes "many new repos
from different owners reach the **identical** star count on the **same** first-seen day". That costs no
API calls, needs no network and runs offline on the registry, which is exactly what this tool promises.

## Recommendations (what the build must do)

1. **A pure `star_packs(reg, min_group=5)` in `core.py`, kept apart from `audit()`.** Group rows by
   `(str(first_seen)[:10], stars)` and keep groups with `size >= min_group`. Each group should look like
   `{"kind": "star-pack", "first_seen": "2026-12-26", "stars": 133, "size": 13, "small": 13,
   "owners": 13, "confidence": "strong", "repos": [sorted keys], "reasons": ["same-first-seen-day",
   "stars:133", "size<=1mb:13/13"]}`. `confidence` is `strong` iff `small * 5 >= size * 4`. Sort groups by
   size descending, then date, then stars, so output is deterministic. Return
   `{"min_group", "summary": {"groups", "repos", "strong", "weak"}, "groups", "skipped"}`.
2. **Skip rows the check can't judge, but don't let it crash.** Skip a row whose value isn't a dict, whose
   key has no `/`, whose `first_seen` is missing or empty, or whose `stars` isn't an `int` (exclude `bool`).
   Count them in the star-pack `skipped`, not the existing one. A missing or non-numeric `size_mb` counts
   as **not small** (conservative: it can only lower confidence). The existing `audit()` skips rows
   without `created_at`. That's independent, so a row lacking `created_at` can still join a star pack.
3. **CLI: `--min-group N` on `check`, default 5.** `N < 2` returns exit 2 with a stderr message, like
   `--gap < 0` does. Text output: the existing lines byte-for-byte, then a header
   `9 star-packs / 102 repos: 8 strong, 1 weak`, then one line per group, for example
   `star-pack (strong) x13 2026-12-26 133★: a/b, c/d, …`. Spell it `133 stars` if you want to avoid
   non-ASCII on a Windows console (cp1252 can't encode ★, and `print` raises `UnicodeEncodeError`).
   **I recommend `stars=133`.** JSON: add a top-level `"star_packs"` object, and keep `summary` unchanged.
4. **Acceptance test against `tests/fixtures/registry_2026-12-26.json`** (copied from the 719-row daemon
   file): 9 groups, 102 repos. The `(2026-12-26, 133)` group has 13 members and the `(2026-12-21, 256)`
   group has 26. **None of the 13 appear in `audit(reg)["groups"][*]["repos"]`.** Also assert 8 strong /
   1 weak, and that `(2026-12-09, 6)` is `strong` (the 80 % boundary). Optionally assert the 12-25 fixture
   gives 8 groups / 89 repos.
5. **Unit tests with made-up rows** (the job requires these): 4 of a kind → no group; 5 repos at
   `size_mb: 50` → one `weak` group; 5 at the same stars split across two dates → no group. Add: exactly
   4 of 5 small → `strong`; one of 5 with non-int stars → no group, `skipped == 1`; and
   `--min-group 1` → exit 2. Keep the overall `def test_` count rising (AC2 requires ≥12).
6. **Update README** ("What it checks" table, `--min-group`, and the JSON shape). Say plainly that
   `star-pack` is evidence, not proof: the `weak` 1★ seed-day group is the known false-positive case.

## Sources

- Registry measurement: `D:/factory/registry.json` (719 rows), worktree `registry.json` (680),
  `tests/fixtures/registry_2026-12-25.json` (691), and `audit()` from this project's `core.py`, all run
  2026-12-26.
- Pending scanner: `worktrees/internal-spam-filter-into-scanner/factory/scanner.py` (grep for the rule).
- He, Kästner et al., "Six Million (Suspected) Fake Stars on GitHub", https://arxiv.org/html/2412.13459v2
  (v1, with 4.5 M figures: https://arxiv.org/abs/2412.13459)
- CMU news, "Fraudsters Use Fake Stars To Game GitHub", https://www.cs.cmu.edu/news/2025/fake-github-stars
- starsift, https://pypi.org/project/starsift
