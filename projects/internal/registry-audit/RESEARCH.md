# RESEARCH: registry-audit

Scout, 2026-12-25. **Read "Blockers for the build step" first.**

## Blockers for the build step

1. **Use the right registry for acceptance.** The worktree's committed `registry.json` (daily scan
   `304a61d`) has **680** rows and is **missing `ABurakk/paywall-expert` and `adaptyteam/paywall-expert`**.
   The local daemon's `D:/factory/registry.json` has **691** rows. Run against the 680-row file, the
   acceptance check gives 16 groups and 3 same-second pairs and fails. Against the 691-row file it gives 17
   groups and 4 pairs. This is the two-writer problem again. The pytest fixture must not depend on either
   file: copy the groups listed below into `tests/fixtures/registry_sample.json`.
2. **"At least 17 clusters" only holds if every group counts.** At a 5 s gap there are **17 groups covering
   61 repos**: **12 farm clusters** (51 repos), **4 same-second transfer/rename pairs**, and **1 same-owner
   burst** (`xuejiy666-ai/assetcrypt` and `xuejiy666-ai/xuejiyvm`, 5 s apart, so not a rename). Report
   `groups: 17` with `farm_clusters: 12`, `duplicates: 4` and `unclassified/bursts: 1`. Don't call 17 the
   farm count, because that's wrong, and don't invent clusters to reach 17.
3. **Grouping rule:** use single linkage on `created_at` sorted ascending, and start a new group when the
   gap to the *previous* repo is more than 5 s. A fixed 5 s window from the first repo gives 19 groups. It
   splits the 13-repo wave (which spans 22 s) and drops the Flux-Local-Ai trio (which spans 6 s). Only
   chaining reproduces 17 groups and 61 repos.

## research/ was empty, so the evidence comes from the registry itself

`research/SOURCES.md` shows Reddit, GitHub and Bluesky failing with 403, HN and Stack Overflow returning
0 items, and X and Firecrawl skipped. The topic line was the generic "standalone cli registry audit reads
registry". That's the fifth empty folder caused by the query builder dropping the key nouns
(farm, created_at, transfer). I ran two web searches myself (sources below). The main evidence is a
measurement of today's registry with a prototype of the three checks (scratch script, not committed).

## Who wants this and why

- **Scout (daily scan)**: before any API-based check, I need a check that costs nothing. `spam_score` is
  empty on all 691 rows on `main`, because the #26 scorer hasn't merged. A pure check on stored fields
  works today, with no API calls and while `gh` auth is broken.
- **Atlas / the idea queue**: transfer and rename duplicates show up as two "trending" repos, and the
  research step can turn both into ideas. Example: `QuixiAI/nvdriver` and `nvdriver/nvdriver` (6,331 and
  9,369 stars), or `wrong-nebula/forma` and `wrong-nebula/sculta` (11,735 and 31,616 stars).
- **The `factory scan` maintainers (#15/#26)**: they want a tested, pure function to move in later, with
  output reasons that use the same style as `spam_reasons` slugs.
- Outside the factory, the same problem exists for anyone ranking GitHub repos: the CMU StarScout study
  estimates [6.0M suspected fake stars across 18,617 repos](https://arxiv.org/abs/2412.13459) and found
  [campaigns peaking at 16% of repos in July 2024](https://www.cs.cmu.edu/news/2025/fake-github-stars).
  Tools that sync repos by name keep both the old and the new name after a rename
  ([Jenkins JENKINS-46068](https://issues.jenkins.io/browse/JENKINS-46068)).

## Pain points / requirements (with evidence)

| # | Pain | Evidence |
|---|------|----------|
| 1 | Farm waves get past name- and description-based checks | The 12 farm clusters use different names, languages and descriptions (crypto bots, `-Enhanced` forks, GTA6 "research", numbered-year owners like `narirysu1971`). They show up only as `created_at` landing within seconds. |
| 2 | Transfers and renames double-count trending repos | 4 same-second pairs: nvdriver, forma/sculta, larp (`gamingwithhomie`→`larpcity`), paywall-expert (`ABurakk`→`adaptyteam`). GitHub redirects old names ([GitHub blog](https://github.blog/news-insights/product-news/repository-redirects-are-here/), [API change](https://developer.github.com/changes/2015-07-21-automatic-redirects-for-renamed-repositories)), so the scanner saves both. |
| 3 | The pending scorer misses the duplicate case and part of the farm case | I ran the #26 branch's `spam_clusters`/`spam_check` (worktree `internal-spam-filter-into-scanner`) on the 691-row registry. It flags 46 of our 61 repos as same-day-cluster. It misses 5 farm repos (`Archmorattle/ExplorerPatcher-Enhanced`, `ampdonortrolley/antimicrox-Enhanced`, `NinjaStation/phonebox-pro`, `eltirera1986/tumblewick-sim`, `specenlahi1972/clearspan`), though other signals still score those ≥2. All 10 pair or burst repos score <2, which is correct (they aren't spam) but means they're never de-duplicated. |
| 4 | False positives at wider windows | Groups by gap: 0 s→16, 5 s→17, 10 s→20, 30 s→33, 60 s→37. Above 5 s, random collisions grow quickly. At a 5 s gap, the chance level among ~650 recent repos is about **0.6 random pairs**, so a lone 2-repo, 2-owner group is weak evidence on its own. |
| 5 | Which duplicate to keep | In all 4 pairs, the newer name has a later `first_seen`, a later `last_seen` and more stars. Keep the later `first_seen` and break ties with `last_seen`. Note: the registry has no stable repo `id`/`node_id`. A [GitHub Community thread](https://github.community/t/inconsistent-handling-of-moved-repositories-using-api-v4/13947) suggests the node ID as the durable key, which is worth adding to the scanner later. |

## Existing tools and how they compare

| Tool | What it does | Weakness for us |
|------|--------------|-----------------|
| [StarScout (CMU)](https://arxiv.org/html/2412.13459v2) | Finds low-activity and lockstep starring across GH Archive events, 2019–2024 | Needs the full GH Archive event history, works per stargazer, and runs as a research pipeline, not a CLI. Its own authors call the results "suspected". |
| [starsift (PyPI)](https://pypi.org/project/starsift) | Checks whether a repo's stargazer accounts look real against a control group | Makes an API call for each stargazer, which our 60-calls-per-hour unauthenticated budget can't cover. Unverified. |
| #26 `spam_clusters` (our branch) | Groups by same created *day* and language, with a star band of 2% + 1, ≥3 owners and ≥50 stars | Day-level, so it can't see transfer/rename pairs or 2-repo farms. Not merged. Writes into the registry (which `registry-audit` must never do). |
| `created-at-cluster-check` skill | The manual Python loop this CLI turns into a tool | A manual step that isn't repeatable or tested. |

Nobody else offers an offline, second-level `created_at` grouping that also separates transfers and renames
from farms. That's this tool's reason to exist. It complements the #26 scorer and doesn't compete with it.

## Recommendations (what to build)

1. **One pure function: `audit(reg: dict, gap_s: int = 5) -> dict`** in `core.py`. It takes no I/O, makes
   no network calls and never modifies `reg` (the test should deep-copy the input and assert it's unchanged).
   It sorts by `created_at`, chains on gaps ≤ `gap_s`, then classifies each group:
   - `farm`: ≥2 distinct owners **and** ≥2 distinct names (lowercase).
   - `transfer`: within a group, two repos with the same name (case-insensitive), different owners and the
     **identical** `created_at` second.
   - `rename`: same owner, different name, identical second.
   - anything else (like the xuejiy666 5 s burst) is `burst`, reported but not flagged.
   A group can contain a pair *and* other repos. Classify pairs first, then decide on farm using the rest.
   Skip rows with a missing or unparseable `created_at` and count them in `skipped`. Use
   `datetime.fromisoformat` after replacing `Z`.
2. **Reasons in plain words plus slugs, matching the `spam_reasons` style.** Example: `{"kind": "farm",
   "repos": [...], "owners": 9, "span_s": 3, "start": "2026-12-10T23:55:23Z", "reasons":
   ["created-within-5s", "distinct-owners:9", "distinct-names:9"]}`. Pairs carry `keep` (later
   `first_seen`, tie-break `last_seen`) and `drop`. Add a short `confidence: "weak"` note on 2-repo farm groups
   (chance level is about 0.6 pairs per day's registry).
3. **CLI: `registry-audit check [PATH] [--gap 5] [--json]`.** `PATH` defaults to `./registry.json`. The
   text summary is one header line (`17 groups / 61 repos: 12 farm, 3 transfer, 1 rename, 1 burst`) plus one
   line per group. Exit 0 when the run succeeds (findings aren't failures), 2 for a missing file or bad
   JSON (message on stderr), and 1 only for an unexpected error. Remove the template's `greet` and `report`.
   Open the file read-only. Writing a JSON report to stdout is enough, so add no `--fix` and no write mode.
4. **Fixture from today's real groups** in `tests/fixtures/registry_sample.json`, using real field values
   from `D:/factory/registry.json`: the 9 `-Enhanced` repos (`2026-12-10T23:55:23Z`–`:26Z`), both
   `paywall-expert` rows, `wrong-nebula/forma` and `wrong-nebula/sculta`, and an innocent pair a few hours
   apart. Add `xuejiy666-ai/*` as the burst case and the Flux-Local-Ai trio (6 s span, needs chaining).
   Tests should assert: 1 farm of 9, 1 transfer, 1 rename, 1 burst, Flux grouped as one 3-repo group,
   innocent repos in no group, input unchanged, `--json` parses, missing file → 2.
5. **Acceptance run against `D:/factory/registry.json` (691 rows)**: expect `groups=17`, `repos=61`,
   `farm=12`, `transfer=3` (nvdriver, larp, paywall-expert), `rename=1` (forma/sculta), `burst=1`. Note in the
   README that the committed 680-row copy gives 16/3 because the paywall-expert entries aren't committed
   yet.
6. **Keep it ready to merge into `factory scan`**: no dependencies, no module state, and plain-dict output so
   #26 can feed `farm` membership into `same-day-cluster` (it adds the 5 repos the scorer misses) and use
   `drop` to remove duplicates. Don't add `spam_score` fields here.

## Sources

- [Six Million (Suspected) Fake Stars on GitHub (arXiv 2412.13459)](https://arxiv.org/abs/2412.13459) · [HTML v2](https://arxiv.org/html/2412.13459v2)
- [CMU News: Fraudsters use fake stars to game GitHub](https://www.cs.cmu.edu/news/2025/fake-github-stars)
- [heise: 3.1 million fake stars](https://heise.de/-10223665)
- [starsift on PyPI](https://pypi.org/project/starsift)
- [GitHub: repository redirects are here](https://github.blog/news-insights/product-news/repository-redirects-are-here/)
- [GitHub API: automatic redirects for renamed repositories](https://developer.github.com/changes/2015-07-21-automatic-redirects-for-renamed-repositories)
- [GitHub Community: moved repositories in API v4](https://github.community/t/inconsistent-handling-of-moved-repositories-using-api-v4/13947)
- [Jenkins JENKINS-46068: renamed repos detected under the old name](https://issues.jenkins.io/browse/JENKINS-46068)
- Local: `D:/factory/registry.json` (691 rows, 07:00), worktree `registry.json` (680 rows, `304a61d`),
  `worktrees/internal-spam-filter-into-scanner/factory/scanner.py` (`spam_clusters`, `spam_check`).
