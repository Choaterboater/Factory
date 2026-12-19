# SPEC: spam score built into the scanner

Owner: **Shell** (Python CLI). Tests: **Sentinel**. Planned by Atlas, 2026-12-19.

## What it does and for whom

`factory scan` currently drops spam with a yes/no regex (`scanner.spammy()`) before the repo reaches the registry.
That leaves no score and no reason, and rows stored before a rule change are never checked again. Scout's daily job
then files the five fastest-rising registry rows as `trending` ideas. Every one of those ideas so far (#1–5, #11,
#18) was spam, astroturf or unsafe, and each was dismissed by hand. This job turns the `trending-spam-filter`
checklist into code:

- a pure scoring function that gives every registry row a `spam_score` and `spam_reasons`;
- `scan` and `list` store and re-score the whole registry;
- `factory list` hides flagged rows by default;
- Scout's trending queue and `factory build` skip flagged rows.

It is for Scout and Atlas, which stop wasting LLM runs and manual `gh api` checks, and for the user, whose `factory
build --run` would otherwise clone and run code from repos that match known malware-campaign patterns.

## Where the code lives (settles the conflict in RESEARCH.md)

- **The feature lives in the factory itself**: `factory/scanner.py` and `factory/daemon.py` at the repo root. Both
  stay stdlib-only. Do **not** write a second implementation in `src/spam_filter_into_scanner/`.
- **This project folder holds the acceptance tests.** They are pytest modules under `tests/` that import the root
  `factory` package. `tests/conftest.py` puts the repo root on `sys.path` (`Path(__file__).resolve().parents[4]`)
  and gives every test a temporary `FACTORY_HOME` (monkeypatch `os.environ`). Real registry rows are copied into a
  committed fixture file, so the tests never read the live `registry.json` or call the network.
- Leave the FastAPI template (`src/`, `tests/test_api.py`) untouched and green. Nothing calls a spam score over HTTP.
- Language: Python ≥ 3.11. The factory code uses the stdlib only, and tests use pytest (already in the `dev` extra).
  Run with this folder's `.factory/project.json` commands: `python -m pip install -e ".[dev]"`,
  `python -m ruff check .`, `python -m pytest -q`. The root suite (`python -m unittest discover -s tests`, run from
  the repo root) must stay green too, because root code changes.

## The rules (fixed, so the tests are plain comparisons)

Every number below was measured against the 505 rows of `D:\factory\registry.json` (2026-12-18). See RESEARCH.md
"Signals and how precise they are". Below, `owner` and `repo` are the two halves of the registry key, and
`nm = repo.replace("-", " ").replace("_", " ")`.

| Order | Reason slug | Weight | Fires when | Shaped by |
|---:|---|---:|---|---|
| 1 | `owner-year` | 1 | `re.search(r"(?:19\|20)\d\d$", owner)` | job text; RESEARCH: weak alone (`kiyo2010`, `zhidun2027`) |
| 2 | `no-language` | 1 | `not entry.get("language")` | job text; RESEARCH: weak alone (`QwenLM/Qwen-SVG`) |
| 3 | `velocity` | 1 | `entry.get("stars_per_day", 0) > 1000` | skill §3; RESEARCH: context only (`morluto/rea`) |
| 4 | `free-api` | 1 | `re.search(r"(?i)\bfree ?(?:ai \|llm ?)?api", nm + " " + description)` | job text; `awesome-free-ai-apis` is real-ish, so weight 1 |
| 5 | `banner-readme` | 2 | `re.search(r"(?i)<p\s+align=\|<img\s+src=", description)` | job text; RESEARCH: 3 hits, 0 FP |
| 6 | `enhanced-fork` | 2 | `re.search(r"(?i)enhanced$", repo)` **or** `re.search(r"(?i)\b(?:unofficial\|community) (?:enhanced )?fork of\b", description)` | job text; RESEARCH P6 (25 hits, 0 FP) |
| 7 | `tiny-size` | 2 | `entry.get("size_kb") is not None and entry["size_kb"] < 50 and entry["stars"] > 1000` | skill §3 (`anomalyco/blood` 4 KB); RESEARCH P5 |
| 8 | `same-day-cluster` | 2 | the row is in a cluster: ≥ 3 rows with empty language and the same `(created_at[:10], stars)` | job text; RESEARCH (8 clusters, 44 repos, 0 FP) |
| 9 | `unsafe-keyword` | 3 | `re.search(r"(?i)jailbreak\|uncensor\|refusal\|abliterat\|nsfw\|破甲", key + " " + description)` | job text; RESEARCH: tight list, leave out `unlimited` and `steal` |
| 10 | `crypto-bait` | 3 | `re.search(r"(?i)seed phrase\|mnemonic\|private key\|crypto wallet\|btcrecover\|vanitygen\|xmrig\|\bminer\b\|mev bot\|sniper bot", nm + " " + description)` | skill §2. Bare `wallet` was **measured and rejected**: it hits `huami1314/Facet` (iOS Wallet cards). |
| 11 | `legacy-bait` | 3 | `scanner.spammy({"name": repo, "description": description})` is true (the existing rules, unchanged) | RESEARCH P2 |

- `score` is the sum of the weights. `reasons` lists the slugs that fired, **in the Order column's order**. A row is
  **flagged** when `score >= SPAM_FLAG` (`SPAM_FLAG = 2`).
- Constants in `factory/scanner.py`: `SPAM_FLAG = 2`, `SPAM_CLUSTER_MIN = 3`, `SPAM_WEIGHTS` (a dict in the order
  above), `SPAM_TINY_KB = 50`, `SPAM_TINY_STARS = 1000`, `SPAM_VELOCITY = 1000`.
- Measured on the full registry with these rules: 103 of 505 rows are flagged. All 23 rows flagged by
  `owner-year` + `no-language` alone are the Blender add-on and game-overlay farm. This number is for information
  only and is **not** an acceptance criterion, because the live registry changes every day.

### Fixture: `tests/fixtures/registry_sample.json`

These are verbatim copies of these 19 rows from `D:\factory\registry.json`, with **two edits**: add `"size_kb": 4` to
`anomalyco/blood` and `"size_kb": 414` to `LaurieWired/GhidraMCP` (both values measured with `gh api repos/<r>
--jq .size` on 2026-12-19). No other row gets `size_kb`. When `score_registry` runs on the whole fixture, it must
give exactly:

| Row | score | reasons |
|---|---:|---|
| `peroroti1973/biomewright` | 4 | `owner-year`, `no-language`, `banner-readme` |
| `AlchemistModify/Sparrow-Wallet-Enhanced` | 3 | `no-language`, `enhanced-fork` |
| `51bodila/all-uncensored-ai` | 4 | `velocity`, `unsafe-keyword` |
| `anomalyco/blood` | 3 | `no-language`, `tiny-size` |
| `chordloadercleanse/crypto-wallet-recovery` | 4 | `no-language`, `crypto-bait` |
| `AnalogLouseLodge/PumpFun-Sniper-Bot` | 7 | `no-language`, `crypto-bait`, `legacy-bait` |
| `rinbayconra1977/mit-institute-free-ai-api` | 3 | `owner-year`, `no-language`, `free-api` |
| `UniteArrowChaos/GTA6-Vice-City-PC-Research` | 3 | `no-language`, `same-day-cluster` |
| `Villageuepincers/GTA6-Vice-City-Port-Research` | 3 | `no-language`, `same-day-cluster` |
| `WraithRegentBeam/GTA6-Vice-City-Windows-Research` | 3 | `no-language`, `same-day-cluster` |
| `YottaFlamingo/GTA6-Vice-City-Desktop-Research` | 3 | `no-language`, `same-day-cluster` |
| `morluto/rea` | 1 | `velocity` |
| `QwenLM/Qwen-SVG` | 1 | `no-language` |
| `kiyo2010/Fujitsu-Kozuchi-PHOTON-Rebuilt-Ver` | 1 | `owner-year` |
| `RitOnchain/awesome-free-ai-apis` | 1 | `free-api` |
| `LaurieWired/GhidraMCP` | 0 | (none) |
| `baidu/Unlimited-SVG` | 0 | (none) |
| `anomalyco/tear` | 0 | (none) |
| `huami1314/Facet` | 0 | (none) |

The table gives 11 flagged rows and 8 clean ones. The clean rows are the "must stay clean" set: real tools, plus the
known false positives of each single signal.

## Features

1. **`spam_check` and `score_registry`** (`factory/scanner.py`). `spam_check(name: str, entry: dict, cluster: bool =
   False) -> tuple[int, list[str]]` is pure: it does no I/O, makes no network call, and leaves `entry` unchanged.
   `score_registry(reg: dict) -> int` finds the clusters in one pass over `reg`. It then writes
   `entry["spam_score"]` and `entry["spam_reasons"]` on **every** row and returns the number of rows whose score or
   reasons changed. *(RESEARCH rec. 1; P1)*
2. **Store, don't drop** (`trending`, `merge`, `cmd_scan`, `cmd_add`). `trending()` keeps only the structural drops
   (`fork`, `archived`, `.github`) and no longer calls `spammy()`. `merge()` also stores `size_kb` (the raw GitHub
   `size`, an int) and keeps `size_mb`. `cmd_scan` and `cmd_add` call `score_registry(reg)` after merging and before
   `save`, so rows stored earlier are re-scored too. *(rec. 2; P1, P2, P5)*
3. **`factory list` shows and filters by score.** The command first runs `score_registry` on the loaded registry and
   saves only if it returned > 0. It then chooses rows: by default only unflagged ones; with `--spam`, only flagged
   ones; with `--all`, every row. `--spam` and `--all` are mutually exclusive. The row format puts the score after
   the stars:
   `f"{e['stars']:>7}★ {e['spam_score']:>2}  {name:<45} {e['language']:<12} {periods:<22} {caps:<28} {e['description'][:70]}"`.
   A flagged row also gets `f"  [spam: {','.join(e['spam_reasons'])}]"` appended. If the default view hid any
   rows, the last line is `f"hidden: {n} flagged as spam (factory list --all to show)"`. *(rec. 4; P7)*
4. **Scout's trending queue skips spam, old rows and repos it has seen** (`daemon.scout_job`). It gains a keyword
   argument `today: dt.date | None = None` (default `dt.date.today()`). After the scan it loads the registry and
   calls `scanner.score_registry(reg)`. The candidates are rows that pass `scanner.in_window(e, "daily", today)`,
   have `spam_score < SPAM_FLAG`, and have no existing idea, of any status, whose `meta.repo` equals the row's name.
   The top 5 candidates by `stars_per_day` are filed as before. Idea meta is `repo=name`, `url=e.get("url")`
   (fixes the current `html_url` key, which is always `None`), `spam_score` and `spam_reasons`. If any in-window
   rows were flagged, it logs one event: `f"Scout skipped {n} spam-flagged repo(s): "` followed by up to 5
   `name (r1,r2)` items joined with `"; "`. *(rec. 3; P3, P4)*
5. **Safety and catalog** (`cmd_build`, `report`). `cmd_build` scores the registry first. Unless `--include-spam`
   is given, it skips flagged rows **before cloning** and prints `f"skip   {name} (spam {score}: {','.join(reasons)})"`.
   Skipped rows do not count toward `--max`. `report()` leaves flagged rows out of every table, and when it hides
   any, the header line ends with `f" · {n} hidden as spam"`. Rows without `spam_score` (old data passed straight
   to `report`) are treated as score 0. *(rec. 4; RESEARCH: the malware-campaign reports)*

## Acceptance criteria

All criteria run offline. "Pytest" means `python -m pytest -q` in this folder, and "root suite" means
`python -m unittest discover -s tests` from the repo root.

1. `python -m pip install -e ".[dev]"`, `python -m ruff check .` and `python -m pytest -q` all succeed in this folder,
   and the template's `tests/test_api.py` still passes without changes.
2. The root suite passes. `tests/test_scanner.py::test_trending_drops_bait_forks_archived` and
   `test_spam_filters_bait_patterns` are rewritten for the new behaviour. `trending()` returns the bait rows, and a
   direct `spammy()` call still flags the same names and descriptions it flagged before.
3. `score_registry` on `tests/fixtures/registry_sample.json` gives exactly the score and reasons in the fixture table
   for all 19 rows, and returns 19 on the first run and 0 on a second run.
4. For every fixture row, `score == sum(SPAM_WEIGHTS[r] for r in reasons)`, and `reasons` is in `SPAM_WEIGHTS` order
   with no duplicates.
5. `spam_check` doesn't change its input: a `copy.deepcopy` of the entry taken before the call is equal to the entry
   after it. It never calls `gh_get`; the test patches `gh_get` to raise.
6. Clusters: after two of the four `GTA6-Vice-City-*` rows are removed from the fixture, the remaining two score 1
   (`no-language` only). With all four present, they score 3. A fifth row with the same date and stars but
   `language="Python"` does not join the cluster and stays clean.
7. `tiny-size` only fires when `size_kb` is present. `anomalyco/blood` without `size_kb` scores 1. A row with
   `size_kb=49` and `stars=1001` fires, and rows with `size_kb=50` or `stars=1000` do not.
8. Each must-stay-clean row from the fixture table keeps its listed score when its description is pasted into a
   different repo name. This covers the keyword traps: `Unlimited` (unsafe list), `Wallet` (crypto list) and
   `free-ai-apis` (weight 1 only).
9. `trending()` with a mocked `gh_get` keeps `Game-Trainer`, `mod-menu` and the "Premium Account Unlocker" items, and
   still drops `.github`, forks and archived repos.
10. `merge()` stores `size_kb` equal to the API object's `size`, and `size_mb` is unchanged.
11. `cmd_scan` with mocked `gh_get` and a registry that already holds a stale row (`spam_score` missing, cheat-style
    description) saves a registry where every row, the stale one included, has `spam_score` and `spam_reasons`, and
    the stale row is flagged with `legacy-bait`. The bait item returned by search is stored and flagged, not dropped.
12. Re-scoring after a rule change: the test stores a row with `spam_score: 0, spam_reasons: []` and a description
    containing "jailbreak". `score_registry` updates it to score 3, `["unsafe-keyword"]`, and returns 1.
13. `factory list` with the fixture registry (patch `scanner.load`/`save` or `REGISTRY`, capture stdout) prints the 8
    clean rows sorted by stars, and its last line is exactly `hidden: 11 flagged as spam (factory list --all to show)`.
    `--spam` prints only the 11 flagged rows, each ending with `[spam: …]` showing its reasons from the table.
    `--all` prints all 19 rows and no `hidden:` line. Passing `--spam --all` together exits with argparse status 2.
14. The `morluto/rea` line in `factory list` is exactly
    `f"{494687:>7}★ {1:>2}  {'morluto/rea':<45} {'TypeScript':<12} "` followed by the periods, capabilities and
    description, built with the Feature 3 format string from that row's stored fields.
15. `factory list` saves the registry when rows lacked a score and does not save on a second call (`save` is called
    once over two calls).
16. Scout's queue (pytest, temporary `FACTORY_HOME`, `today=dt.date(2026, 12, 12)`, `scan=lambda: None`,
    `scanner.load` patched to return the fixture): it files no idea for any flagged row, files none for rows created
    before 2026-12-11, and its event log has one event starting `Scout skipped 5 spam-flagged repo(s): `. Those 5 are
    the 4 GTA6 rows and `anomalyco/blood`, all created 2026-12-12 with `daily` in their periods. The filed repos are
    exactly `{"huami1314/Facet"}`. Run the same test with `blood`'s `size_kb` removed: it scores 1 and gets filed, and
    the event says 4.
17. Scout dedupes by repo: an existing `dismissed` idea with `meta.repo == "huami1314/Facet"` and different text
    stops it from being filed again (0 trending ideas filed). A second `scout_job` run on the same day as AC 16 also
    files 0 trending ideas.
18. A filed trending idea's meta has `repo`, a non-empty `url` equal to the registry row's `url`, `spam_score` and
    `spam_reasons`.
19. `factory build` with the fixture registry and `subprocess.run` patched: it never calls `git clone` for a flagged
    row, and prints `skip   peroroti1973/biomewright (spam 4: owner-year,no-language,banner-readme)`. With
    `--include-spam`, it does try to clone a flagged row.
20. `report()` on the fixture registry, with every row tagged `manual`, contains no flagged repo name, contains all 8
    clean names, and has a header ending in `· 11 hidden as spam`. `report()` on rows without `spam_score` does not
    raise.
21. `factory/scanner.py` and `factory/daemon.py` import nothing outside the stdlib and the `factory` package
    (checked by a test that parses their imports with `ast`).

## Task list (Shell builds, Sentinel writes tests 3–21)

1. Create `tests/conftest.py` (repo root on `sys.path`, temporary `FACTORY_HOME` per test) and
   `tests/fixtures/registry_sample.json` (19 rows copied verbatim, plus the two `size_kb` edits).
2. Add the constants, `spam_check` and `score_registry` to `factory/scanner.py` (Feature 1). Leave `spammy()` as it is.
3. Change `trending`, `merge`, `cmd_scan` and `cmd_add` (Feature 2). Update the two root tests (AC 2).
4. Add the score and filter to `cmd_list`, and `--spam`/`--all` to `register()` (Feature 3).
5. Add `--include-spam` and the skip to `cmd_build`, and leave flagged rows out of `report()` (Feature 5).
6. Change `daemon.scout_job` (Feature 4): the `today` kwarg, the window, the spam and repo-dedupe filters, the meta
   fix and the skip event. Check that the root `tests/test_idea_research.py` still passes.
7. Write `tests/test_spam_score.py` (AC 3–8), `tests/test_scanner_spam_cli.py` (AC 9–15, 19–21) and
   `tests/test_scout_queue.py` (AC 16–18; build the daemon the way `IdeaJobsTest.setUp` does in the root
   `tests/test_idea_research.py`).
8. Update `skills/trending-spam-filter/SKILL.md` §1: point to `factory list --spam` for the scored signals and say
   that the checklist is now only for the deep checks (renamed, owner age, root files). Update this folder's README
   to say where the code lives.
9. Run ruff and pytest here and the root suite, all green, then commit.

## Out of scope (reviewer: don't ask for these)

- Deep checks that need an extra `gh api` call per repo: owner account age, root-file listing, renamed or
  transferred detection (`gamingwithhomie/larp` → `larpcity/larp`), and a `--deep` flag. They stay in the skill text.
- Flagging on velocity alone. `walidboulanouar/freefall`, `gamingwithhomie/larp` and `wrong-nebula/forma` score 1 by
  design. The repo dedupe and the daily window are what keep them out of Scout's queue.
- A console-emulator rule for `larp`, StarScout-style stargazer analysis, and GH Archive data.
- Spam columns and filters in the `factory serve` HTML dashboard.
- A FastAPI endpoint, or any change to `src/spam_filter_into_scanner/`.
- Re-checking or dismissing ideas already in `factory.db` (#1–5, #11, #18 are already dismissed by hand).
- Tuning the rules against the live registry, which changes daily. The fixture is the contract.
- CI workflow changes.
