# RESEARCH: catch the HTML star-farm wave

Job: the branch's `score_registry` lets most of the 2026-12-18 wave through: 14 repos with `language: HTML`, all at exactly 133★.
This file covers that job. The research from the first build (which defined the rules and the P1–P6 numbers cited in SPEC.md)
is kept unchanged below, under **Appendix**.

## Evidence base (read this first)

`research/` is empty. Hacker News, GitHub and Stack Overflow returned 0 items, Reddit and Bluesky returned 403, and X and
Firecrawl had no keys (`research/SOURCES.md`). So the evidence here is:

1. **Our own data**: the branch's `factory/scanner.py` run against the live `D:/factory/registry.json` (530 rows, 2026-12-19 07:00).
2. **One GitHub search per window**, unauthenticated, which still returns `forks_count`, `homepage`, `has_pages` and raw `size`
   (`search/repositories?q=created:>2026-12-10 stars:>100`, plus the same for 2026-12-17..18; 188 repos). This is the set the
   false-positive checks below use.
3. Two web searches. Sources are linked where they are used.

`gh auth status` reports **the token is invalid**. This is also why the last build's `pr create` failed (see below). All API
calls here were anonymous (60/h).

## Who wants this and why

- **Scout and Atlas (the daily trending queue).** Every unflagged row can become an idea. Today 9 of the 14 HTML wave rows
  score **0**. They are game "radar" and wall-hack pages, a "LoL auto tool", an "Enshrouded server setup", and so on.
- **Anyone running `factory build --run`.** These repos are not just noise. In Dec 2026 two campaigns used star-inflated repos
  for malware: fake game cheats, cracked software and "local AI tools" in one, and **GitHub Pages download sites** in the
  other. The second campaign created 270 new accounts between 27 and 28 Nov
  ([Help Net Security: Mops Stealer, 3,500 repos / 350 accounts](https://helpnetsecurity.com/2026/12/09/github-infostealer-campaign-mops-stealer);
  [BleepingComputer: fake Windows apps on GitHub Pages](https://bleepingcomputer.com/news/security/hackers-flood-github-with-fake-windows-apps-in-clickfix-attacks);
  [Dark Reading](https://darkreading.com/application-security/github-infostealer-campaign-faked-legitimacy-months)).
  Every one of the 16 HTML wave repos in our search sample has `has_pages: true`. This is the Pages variant.

## Pain points (measured on the live registry)

| # | Gap | Evidence |
|---|-----|----------|
| G1 | **`same-day-cluster` only groups rows with no language.** `spam_clusters()` skips any row where `e.get("language")` is set, so 14 HTML rows at `(2026-12-18, 133★)` form no cluster. | `factory/scanner.py` `spam_clusters`. Live run: 5/14 flagged, all only by `unsafe-keyword` (the `*-nsfw-mod` repos). The other 9 score 0. |
| G2 | **Clusters must have exactly the same star count.** Waves drift by a few stars: the waifu family is 502/500/495★ (Python, 2026-12-17). The 12-05 no-language wave is 177/178/179/180★. A Rust Pages wave in the search sample is 351/352★ ×7 (2026-12-15). | Live registry and search sample |
| G3 | **`tiny-size` can't fire today.** No live row has `size_kb` (0/530) because only rows touched by a scan on this branch get it. The rule also needs >1000★, and the waifu repos are **7 KB at ~500★** (measured: `arkanapatrick/AI-Waifu-Generator` 7 KB, `anbianpatrick/AI-Manga-Girl-Generator` 7 KB). | `merge()` sets `size_kb` and nothing backfills it. `SPAM_TINY_STARS = 1000` |
| G4 | **The HTML wave isn't tiny either.** It's 286–387 KB (a built Pages site), so lowering the size threshold can never catch it. Only a cluster rule or a "no forks" rule does. | Search sample: all 16 at 286–387 KB, `forks: 0`, `has_pages: true` |
| G5 | **The registry drops `forks_count` and `homepage`.** These two fields separate the waves best: every wave repo has 0–2 forks, and the waifu family shares one off-site redirector homepage (`dchai.in/g/github.com/ss`) across 3 owners (a second `…/sn` link is shared by 2 more). | `merge()` stores neither. Search sample |
| G6 | **The same description under different owners isn't a signal.** 8 `Lossless-Scaling*` repos from 8 owners share one description (two at 1355★ and 961★, HTML). Today they score 0–1. | Live registry |
| G7 | **The fix from the last build isn't committed.** In this worktree `factory/scanner.py`, `daemon.py`, `tests/test_scanner.py` and `skills/trending-spam-filter/SKILL.md` show as modified. The commit `2d21047` only contains `projects/…`, and its PR failed (`gh` 401). | `git status`, `.factory/build.json` (`pr_url: null`) |

## Candidate rules, measured

All simulated on the live registry, after the branch's current scoring (110/530 already flagged).

| Rule | Newly flagged | False positives found | Notes |
|---|---:|---|---|
| Cluster key `(day, language, stars)`, keep `''` as its own language, ≥ 3 rows, **≥ 3 distinct owners**, **stars ≥ 50** | **+9** (all of the HTML wave) | 0 | Keeps all 44 rows of the current no-language clusters. The floor matters: `(2026-12-08, 1★)` has 7 real repos (4 Python). The owner rule keeps out `veristack-ai/*` (one org, 4 repos at 227★). |
| As above, but **star band**: within 2% (+1★) of the run's lowest | **+16** | 0 | Adds the waifu pair, `ai-image-upscaler`/`ai-crypto-signals` (179/180, next to the 177/178 wave), `DolphinPro`/`OllamaDesktop` (596/593), `ashu001-001/ai-video-generator` (135, HTML). |
| Same band at 5% | +25 | **yes**: `Linus-Ma/CryptoPerpML`, `oil-oil/xhs-check`, `AlibabaResearch/SparkDiffusion`, `bigai-nlco/Doppio`, … | Too loose. Don't use it. |
| A language-agnostic cluster (just drop the `no language` check) | | **yes**: `(2026-12-14, 89★)` puts 3 unrelated real repos together, and `(2026-12-06, 112★)` would pull in `Eas00000n/persona-loop` (Python) | This is why the key needs the language. |
| **Duplicate description**: the first 60 normalised chars (≥ 40) are shared by ≥ 2 owners | **+10** | 0 | The 8 Lossless-Scaling repos and 2 "EA DLC Unlocker 2026" repos. It's a registry-wide pass, like clusters. |
| **Low forks**: `forks * 100 < stars` and `stars ≥ 100` (needs `forks` stored) | the whole HTML wave, all waifu/"uncensored" repos, a Rust Pages wave | 3 that I can't settle (`ftooling/fcode` 178★/1, `ozgurdesign/irogasane` 175★/1, `bharinosha/portfolio-analysis` 580★/4) | Practitioners put healthy forks at 10–25% of stars and manipulated repos below 5% ([daily.dev summary](https://daily.dev/posts/tesfzwmhk); [DEV: spotting fake stars](https://dev.to/alanwest/how-to-spot-fake-github-stars-before-they-burn-you-28op)). They also say it isn't proof on its own, so give it **weight 1**. At 1% it leaves `anomalyco/blood` (33/2529 = 1.3%) and `izulin/thinmatmul` (2/155) alone. |
| **Tiny and no forks**: `size_kb < 50`, `stars ≥ 100`, `forks * 100 < stars` | waifu ×4, `stefaniaeth2/uncensored-…` (1 KB), `BraDeep-AI/AI-HotStuff` (0 KB), `MURAD135/AgeBloom` (14 KB) | 0 in the sample | Real tiny repos have forks: `IdentityCop/car-negotiation-skill` 17 KB/125 forks, `cayden970207/pixel-barista` 6 KB/9 forks, `os6/nocamera` 41 KB/30. Lowering plain `tiny-size` to 100★ **would** flag those. |

With the band cluster and duplicate description combined, +26 rows get flagged (136/530). The sentinels are unchanged: `morluto/rea` 1,
`LaurieWired/GhidraMCP` 0, `huami1314/Facet` 0, `anomalyco/tear` 0. `anomalyco/blood` stays at 3, as SPEC.md expects.

## Existing tools people use or compare

| Tool | What it does | Weakness for us |
|---|---|---|
| StarScout ([He et al., ICSE 2026](https://arxiv.org/abs/2412.13459)) | Finds lockstep starring across GH Archive events. Most campaign repos are short-lived malware posing as pirated software, game cheats or crypto bots. | Needs stargazer event data, which is too heavy for a daily scan. It confirms that bursts of identical behaviour are the signal, which is our cluster rule. |
| `fake-star-audit` ([PyPI via Socket](https://socket.dev/pypi/package/fake-star-audit)), [`frasermarlow/fake-stars`](https://github.com/frasermarlow/fake-stars) | Check each repo's stargazer accounts (age, activity) and the fork ratio | Reading stargazer lists is per repo and slow. [`starsift`](https://pypi.org/project/starsift) notes that in 2026 GitHub limited who can see the stargazer list, which broke these checkers. |
| Socket alerts ([blog](https://socket.dev/blog/3-7-million-fake-github-stars-a-growing-threat-linked-to-scams-and-malware)) | Low activity plus clustering heuristics | A hosted product, not something we can embed. Same idea as ours. |
| Our `trending-spam-filter` skill (manual checklist) | Deep `gh api` checks per repo | Runs after the scan. The point of this project is that the scan does it. |

## Recommendations (what the build must do)

1. **Put the language in the cluster key and add a star floor and an owner count (fixes G1).** Group by
   `(created_at[:10], language or "", stars)`. Keep a cluster only if it has ≥ `SPAM_CLUSTER_MIN` (3) rows, ≥ 3 distinct owners
   and `stars ≥ 50` (new `SPAM_CLUSTER_FLOOR`). Keep the slug `same-day-cluster` and weight 2. Test: the 14 HTML rows from the
   live registry all get `same-day-cluster`. `veristack-ai/*` (one owner) and the `(2026-12-08, 1★)` group stay clean.
2. **Match stars within a band instead of exactly (fixes G2).** Inside each `(day, language)` group, sort by stars and start a
   new run whenever a row exceeds `lowest * 1.02 + 1`. Keep the factor at **2%** as a constant (`SPAM_CLUSTER_BAND`), because
   5% brought in real repos. Test: 502/500/495 Python forms a cluster, while 89/89/93 across three languages and 114/117/119
   Python (5% band) don't.
3. **Add a `dup-description` rule, weight 2 (fixes G6).** Normalise (lowercase, collapse whitespace), take the first 60 chars,
   require ≥ 40, and fire when ≥ 2 distinct owners share it. It runs in the same registry-wide pass as clusters. Test it with
   the Lossless-Scaling family. An empty or short description must never fire.
4. **Store `forks` (and `homepage`) in `merge()`, and add `no-forks` (weight 1) and `tiny-no-forks` (weight 2) (fixes G3–G5).**
   `no-forks`: `forks is not None and stars >= 100 and forks * 100 < stars`. `tiny-no-forks`: the same plus `size_kb < 50`.
   Like `tiny-size`, both must stay silent when the field is missing, so old rows aren't punished for data they don't have.
   Keep `tiny-size` (>1000★) as it is, because SPEC.md and the tests depend on `anomalyco/blood`. Optionally add
   `shared-homepage` (weight 2: the same non-GitHub homepage URL across ≥ 2 owners). It catches the waifu family outright.
5. **Backfill, or say plainly that rows are stale.** `size_kb`/`forks` only arrive when a scan refreshes a row. Either refresh
   rows in the 30-day window from the search results (which return these fields) or document that rows outside it never get
   them. Don't add one `gh api repos/` call per row: the token is invalid today, and anonymous calls are limited to 60/h.
6. **Ship the uncommitted root changes (G7).** Commit `factory/scanner.py`, `daemon.py`, `tests/test_scanner.py` and the skill
   with this change. Run the root `python -m unittest discover -s tests` *and* this project's `pytest`. The project workflow is
   path-filtered to `projects/internal/spam-filter-into-scanner/**`, so CI won't run the root suite for scanner changes.
   `gh auth login` is needed before any PR can open.

Fixture note for the tests: add a few rows to `tests/fixtures/registry_sample.json` from the live registry. Use 3+ HTML rows at
(2026-12-18, 133★) with different owners, the 3 waifu rows (502/500/495, Python, 2026-12-17), 2 Lossless-Scaling rows, and the
negatives `veristack-ai/*` ×3 and `Linus-Ma/CryptoPerpML` + `oil-oil/xhs-check` + `directed-games/charbaby`.
Measured values: HTML wave 286–387 KB with forks 0, and waifu 7 KB with forks 0–1.

---

# Appendix: research from the first build (unchanged)

## RESEARCH: spam filter built into the scanner

**Note on the evidence.** `research/` is empty. Reddit, GitHub and Bluesky returned 403 errors, HN and Stack Overflow
returned 0 items, and X and Firecrawl were skipped (see `research/SOURCES.md`). That is expected for an internal
tool. The evidence below comes from three places instead:

1. The factory's own code (`factory/scanner.py`, `factory/daemon.py`, `factory/state.py`).
2. The live data: `D:\factory\registry.json` (505 repos) and the `ideas` table in `D:\factory\factory.db`.
3. Two web searches on prior art for detecting fake stars.

Every signal below was **measured against the 505 real registry rows**. The numbers are counts from that data, not
estimates.

## Who wants this and why

- **Scout** (daily `scout_job`) files the top 5 registry repos by `stars_per_day` as `trending` ideas. Every
  trending idea so far (#1–5, #11, #18) was dismissed by hand as spam, astroturf or unsafe. The verdicts sit in
  `meta.scout.spam` or `meta.atlas.why`, so each one cost a manual `gh api` check and an LLM run.
- **Atlas** (`atlas_job`) already refuses raw `trending` ideas unless they are ranked (`daemon.py:415`). This tells
  us the raw feed isn't trusted, but nothing upstream fixes it.
- **The `trending-spam-filter` skill** (`skills/trending-spam-filter/SKILL.md`) is a text checklist. Nothing
  enforces it, so it only works when an agent remembers to run it.

## Current behaviour and pain points (from the code and data)

| # | Pain point | Evidence |
|---|---|---|
| P1 | **Spam is dropped without a trace, not scored.** `trending()` filters with `spammy()` *before* `merge()`, so the registry keeps no score and no reason, and nobody can audit a drop. | `factory/scanner.py:106` |
| P2 | **Stored rows are never re-scored.** The current `spammy()` flags 20 rows *already in* the registry (e.g. `AnalogLouseLodge/PumpFun-Sniper-Bot`, `EchoAeromancer/hwid-spoofer`). They were stored before the regex was extended and have stayed there since. | one-off run of `scanner.spammy()` over `registry.json` |
| P3 | **Scout ranks the whole registry by all-time velocity.** Today's top 5 would be `walidboulanouar/freefall`, `gamingwithhomie/larp`, `wrong-nebula/forma`, `morluto/rea`, `wrong-nebula/sculta`. Four of them were already dismissed as ideas. | `daemon.py:380` |
| P4 | **Idea dedupe compares text, not repo.** A renamed or edited description creates a new idea for the same project (larp: #2 `gamingwithhomie/larp` and #3 `larpcity/larp`). | `state.py:196` |
| P5 | **`size_mb` is rounded, so "stars without code" can't be detected.** `round(size/1024)` turns both a 4 KB stub and a 400 KB real tool into `0`. 17 rows have 0 MB and more than 1k★. That includes real tools such as `LaurieWired/GhidraMCP` (12k★, Java) and `openai/mcpfs`, next to the empty `anomalyco/blood` (4 KB, per the skill). | `scanner.py:141` |
| P6 | **Fake forks get past the `fork` filter.** "Unofficial enhanced fork of X" and "Community fork of X" repos are new repos (`fork: false`). There are about 30 such rows, all with no language. | registry: `*-Enhanced`, `Community fork of …` |
| P7 | **`factory list` and the catalog show spam next to real tools**, with no flag and no option to hide it. | `cmd_list`, `report()` |

## Signals and how precise they are on real data

These are hit counts over the 505 registry rows. "FP" means a false positive: a real repo the signal flagged.

| Signal (from the job / skill) | Hits | False positives seen | Verdict |
|---|---|---|---|
| Owner name ends in a year (`(19\|20)\d\d$`) | 31 | `kiyo2010` (C++), `zhidun2027` (C), `xuliang2024` (TS) | **Weak alone.** Owner-year **plus** no language: 28 hits, all spam (Blender add-on farm, Dota/PoE overlays). |
| No language detected | 128 | `QwenLM/Qwen-SVG`, `MiniMax-AI/MiniMax-M4`, `warpdotdev/open-factory-spec` | **Weak alone.** Fresh model and spec repos from organizations often have no code yet. |
| Banner-only README | 3 | none | **Strong, and it costs no API call.** It shows up in the *description* as `<p align="center"<img src="docs/banner.png"` (`peroroti1973/biomewright`, `bigedpauprof1983/commonvault`, `righrasliastif1987/quadsmith`). |
| `-Enhanced` / "Unofficial enhanced fork" / "Community fork of" | ~30 | none seen | **Strong.** Includes crypto tools: `btcrecover-Enhanced`, `Sparrow-Wallet-Enhanced`, `vanitygen-plusplus-Enhanced`, `XMRigEnhanced`. |
| "free API" in name or description | 3 | none | Medium (`mit-institute-free-ai-api`, `patchmind-free-api-for-blend`, `freellmapi-hub`). |
| Jailbreak / uncensored / refusal keywords | 14 with a broad regex | `baidu/Unlimited-SVG`, `MuhammadShahzeb123/Unlimited-Astra` ("unlimited"); `AreaScreenSteal/...` ("steal" in the owner name) | **Strong, if the list is tight.** Use `jailbreak`, `uncensor`, `refusal`, `abliterat`, `nsfw`, `破甲`. Leave out `unlimited` and `steal`. True hits: `51bodila/all-uncensored-ai`, `0xSero/obliterate-model`, `1276486/ZERO-X-Bypass-Jailbreak`, `Minglink/Antigravity-jailbreak`, `paipiange/uncensored-nsfw-ai-zh`. |
| Same-day cluster: same `created_at` date, same star count, no language | 8 clusters, 44 repos | none | **Strong, but it needs a pass over the whole registry, not one repo at a time.** E.g. 2026-12-06 has 13 repos at exactly 112★; 2026-12-12 has 4 `GTA6-Vice-City-*` repos at 216★. |
| More than 1k★/day | 14 | `morluto/rea` (a real tool we use) | **Context only.** Never enough to flag on its own. |
| Size under 50 KB with more than 1k★ | n/a today | n/a | **Needs raw `size_kb` stored** (P5). The 0 MB proxy wrongly catches GhidraMCP. |
| Crypto wallet, seed phrase, keygen, miner | ~8 | none | Auto-reject under the skill's rules (`crypto-wallet-recovery`, `kaspa-gpu-miner`, `vanitygen`). |

## Existing tools and prior art

| Tool | What it does | Weakness for us |
|---|---|---|
| Our `scanner.spammy()` | Regex on name and description (cheats, cracks, "portable Windows x64", keyword-stuffed lists) | Returns a boolean only, keeps no reasons, and runs only at scan time (P1, P2) |
| Our `trending-spam-filter` skill | Full checklist, including renamed repos, owner age, size and the two-signal rule | Prose only, so no code enforces it, and several checks need extra `gh api` calls per repo |
| StarScout ([He et al., ICSE 2026](https://arxiv.org/abs/2412.13459); [CMU news](https://www.cs.cmu.edu/news/2025/fake-github-stars)) | Detects lockstep starring (a CopyCatch-style method) across all GitHub events. Found about 6M suspected fake stars and 18,617 campaign repos, 2019–2024. | Needs stargazer event data (GH Archive), which is far too heavy for a daily scan. Its finding that campaigns appear as *bursts of identical behaviour* supports our cheap same-day/same-stars cluster signal. |
| Malware-campaign reports ([BleepingComputer: fake Windows apps](https://bleepingcomputer.com/news/security/hackers-flood-github-with-fake-windows-apps-in-clickfix-attacks); [CSO: 3,500 malicious repos](https://www.csoonline.com/article/4258449/over-3500-malicious-github-repos-expose-blind-spots-in-supply-chain-defenses.html); [Computing: fake stars inflate malicious repos](https://computing.co.uk/news/2025/security/fake-github-stars-inflating-malicious-repositories)) | Describe the pattern we see: repos with no code and a README that links to a download, bought stars, and hundreds of accounts created in a day or two | Not tools. They confirm the "no language + README-only + cluster" pattern is malware distribution, not just noise. That makes it a safety issue for an agent that clones and builds (`factory build --run`), not only a quality issue. |

## Conflict to settle in the plan step

The project was generated from the **api-fastapi** template and has its own CI
(`.github/workflows/internal-spam-filter-into-scanner.yml`, ubuntu, ruff + pytest in this folder). The job, though,
is to change **`factory/scanner.py` and `factory/daemon.py`**. Those are stdlib-only (see the module docstring), are
tested with `unittest` under the root `tests/`, and run in the root `factory.yml` CI. No FastAPI service calls a spam
score. Recommendation: build the feature in `factory/` and add its tests to `tests/test_scanner.py` and
`tests/test_idea_research.py`. Keep this folder's template CI green. If the pipeline needs code in this folder, it
should be no more than a thin wrapper around the same pure function. Do not make it a second implementation.

## Recommendations (what we must build)

1. **A pure, stdlib-only scoring function in `factory/scanner.py` that returns `(score, reasons)`.**
   Example: `spam_check(entry, registry=None) -> tuple[int, list[str]]`. The reasons are short slugs such as
   `owner-year`, `no-language`, `banner-readme`, `enhanced-fork`, `free-api`, `unsafe-keyword`, `same-day-cluster`,
   `tiny-size` and `legacy-bait` (the current `spammy()` rules). Apply the skill's two-signal rule through weights:
   weak signals (`no-language`, `owner-year`, velocity) score 1; strong signals (`banner-readme`, `enhanced-fork`,
   cluster) score 2; auto-reject signals (`unsafe-keyword`, crypto wallet/keygen/miner, `legacy-bait`) score 3.
   A repo is flagged at **score ≥ 2**. With these weights, `morluto/rea`, `LaurieWired/GhidraMCP`, `QwenLM/Qwen-SVG`
   and `kiyo2010/...` stay unflagged.
2. **Store, don't drop.** `trending()` should stop filtering with `spammy()`. Instead, `merge()` writes
   `spam_score`, `spam_reasons` and the raw `size_kb` next to `size_mb` (fixes P1 and P5). Keep the cheap structural
   drops (`fork`, `archived`, `.github`). **Re-score every row on each `scan`**, and on `factory list` when a row has
   no score yet, so the 20 stale rows and any future rule change apply to existing data (P2). The cluster signal needs
   the whole registry, so compute it in one pass after merging.
3. **Scout's trending queue skips flagged repos and works from recent rows only.** In `scout_job`, filter out
   `spam_score >= 2`, limit to rows seen in the current scan period, and skip any repo that already has an idea
   (match on `meta.repo`, not on text; fixes P3 and P4). Copy `spam_reasons` into the idea's `meta.scout.spam` when a
   flagged repo is skipped on purpose, so Atlas can see why.
4. **Make the score visible.** `factory list` shows the score with a `--spam` / `--no-spam` filter (hide flagged
   rows by default). The CATALOG and dashboard either hide flagged rows or mark them, and `factory build` skips
   flagged repos unless `--include-spam` is passed. That last part is a safety requirement: these patterns match known
   malware campaigns.
5. **No extra network calls by default.** Every signal above can be computed from the search API object the scan
   already fetches. Owner account age and the root-file listing each need one `gh api` call per repo, and the GitHub
   API was already rate-limited today (`SOURCES.md`). Make them opt-in (e.g. `factory scan --deep`) or leave them in
   the skill.
6. **Tests use real registry rows as fixtures (Sentinel).** Cover at least: flagged `peroroti1973/biomewright`
   (banner), `AlchemistModify/Sparrow-Wallet-Enhanced`, `51bodila/all-uncensored-ai` and a 3-repo same-day/same-stars
   cluster. Not flagged: `morluto/rea`, `LaurieWired/GhidraMCP` (small and real), `QwenLM/Qwen-SVG` (no language
   only), `kiyo2010/...` (owner-year only) and `baidu/Unlimited-SVG` (keyword false positive). Also test that
   `scout_job` never files a flagged repo, and that a stored row is re-scored after the rules change.

Sources: [arXiv 2412.13459](https://arxiv.org/abs/2412.13459) ·
[CMU news](https://www.cs.cmu.edu/news/2025/fake-github-stars) ·
[BleepingComputer](https://bleepingcomputer.com/news/security/hackers-flood-github-with-fake-windows-apps-in-clickfix-attacks) ·
[CSO Online](https://www.csoonline.com/article/4258449/over-3500-malicious-github-repos-expose-blind-spots-in-supply-chain-defenses.html) ·
[Computing](https://computing.co.uk/news/2025/security/fake-github-stars-inflating-malicious-repositories)
