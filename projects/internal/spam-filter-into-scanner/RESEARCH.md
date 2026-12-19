# RESEARCH: spam filter built into the scanner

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
