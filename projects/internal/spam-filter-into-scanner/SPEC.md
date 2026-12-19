# SPEC: catch the HTML star-farm wave (spam score, part 2)

Owner: **Shell** (Python CLI). Tests: **Sentinel**. Planned by Atlas, 2026-12-19.
Part 1 (the first build: rules 1–11, `list`/`build`/`report`/Scout) is still in force and is kept unchanged below,
under **Part 1**. Nothing in Part 2 may change a Part 1 acceptance criterion's expected output.

## What it does and for whom

On 2026-12-18 a star farm published at least 139 GitHub Pages repos, all `language: HTML`, all at exactly 133★ with 0 forks:
game "radar" pages, "nsfw-mod" pages, "LoL auto tool" and so on. 14 of them are in our registry, and the branch's
`score_registry` flags only the 5 whose name says `nsfw`. The other 9 score **0** and go straight into Scout's trending queue
and `factory build --run`. RESEARCH.md G1–G6 found why. The cluster rule only groups rows with **no language** and needs
an **exact** star match. The registry stores neither `forks` nor a usable size. Nothing notices 8 owners sharing one
description. Part 2 makes the cluster rule language-aware and tolerant of star drift. It also adds a duplicate-description rule and
stores `forks` so two "no forks" rules can fire. It is for Scout and Atlas (fewer junk ideas) and for the user, whose
`factory build --run` would otherwise clone a repo from a campaign that matches the Dec 2026 GitHub Pages malware pattern
(RESEARCH: "Who wants this").

## Where the code lives (unchanged from Part 1)

Root `factory/scanner.py` (stdlib only). Acceptance tests are pytest modules in this folder's `tests/`, importing the
root `factory` package through the existing `tests/conftest.py`. Do not touch `src/spam_filter_into_scanner/` or
`tests/test_api.py`. Python ≥ 3.11. Commands (from `.factory/project.json`, run in this folder):
`python -m pip install -e ".[dev]"`, `python -m ruff check .`, `python -m pytest -q`. The root suite
`python -m unittest discover -s tests` (from the repo root, system Python) must stay green too.

## Rule changes (exact, so the tests are plain comparisons)

New constants in `factory/scanner.py`: `SPAM_CLUSTER_FLOOR = 50`, `SPAM_CLUSTER_OWNERS = 3`,
`SPAM_CLUSTER_BAND_PCT = 2`, `SPAM_DUP_CHARS = 60`, `SPAM_DUP_MIN = 40`, `SPAM_DUP_OWNERS = 2`,
`SPAM_NOFORK_STARS = 100`. Part 1 constants keep their values.

`SPAM_WEIGHTS` keeps its 11 Part 1 slugs in their order. Three slugs are **appended** in this order, so `reasons` lists them last:

| Order | Slug | Weight | Fires when | Shaped by |
|---:|---|---:|---|---|
| 8 | `same-day-cluster` (**changed**) | 2 | the row is in a cluster found by the new `spam_clusters` (below) | G1, G2 |
| 12 | `dup-description` | 2 | the row's description key (below) is shared by ≥ `SPAM_DUP_OWNERS` distinct owners | G6 |
| 13 | `no-forks` | 1 | `forks is not None and stars >= 100 and forks * 100 < stars` | G4, G5; weight 1 because a low fork count is not proof on its own (RESEARCH: 3 unresolved real repos) |
| 14 | `tiny-no-forks` | 2 | `no-forks` fires **and** `size_kb is not None and size_kb < SPAM_TINY_KB` | G3; real tiny repos have forks (`pixel-barista` 6 KB / 9 forks) |

Here `forks = entry.get("forks")`, `stars = entry.get("stars") or 0`, `size_kb = entry.get("size_kb")`.
`tiny-size` (rule 7, >1000★) stays as it is. A row with no `forks` key never fires rules 13 or 14.

**`spam_clusters(reg)`, the new algorithm** (replaces the "no language, exact stars" version):

1. Skip rows whose `created_at` is missing or empty. Group the rest by `(created_at[:10], language or "")`. A row with
   no language is a group of its own kind, `""`, so the Part 1 no-language clusters still form.
2. In each group, sort rows by `(stars or 0, name)` ascending. Walk them and build runs. The run's **base** is the
   stars of its first row. A row starts a new run when `stars * 100 > base * (100 + SPAM_CLUSTER_BAND_PCT) + 100`
   (base 100: 103 joins, 104 starts a new run; base 133: 136 joins, 137 doesn't). Use integer maths and no floats.
3. A run is a cluster when it has ≥ `SPAM_CLUSTER_MIN` (3) rows, ≥ `SPAM_CLUSTER_OWNERS` (3) distinct owners
   (`name.split("/")[0].lower()`), and `base >= SPAM_CLUSTER_FLOOR` (50).
4. Return the set of names in all clusters. Its signature and return type are unchanged.

The **2 %** band is deliberate. A 5 % band was measured to pull in real repos (`Linus-Ma/CryptoPerpML`, `oil-oil/xhs-check`, …).

**`dup_descriptions(reg)`** (new, also registry-wide): the key is `" ".join((description or "").lower().split())[:60]`.
A key with `len(key) < 40` is ignored. Return the set of names whose key is shared by rows from ≥ 2 distinct owners
(case-insensitive). Two repos from **one** owner with the same description don't fire.

`score_registry` computes both sets once, then calls `spam_check(name, entry, cluster=..., dup=...)`. The new keyword
`dup: bool = False` keeps every existing call valid. `spam_check` stays pure.

**`merge()`** also stores `homepage=repo.get("homepage") or ""`. It sets `forks=int(repo["forks_count"])` **only
when `"forks_count"` is in the API object**. Otherwise it leaves any stored `forks` alone, so mocks and old rows
without the field never fire rules 13 and 14. No rule reads `homepage` yet (see Out of scope).

**Stale rows (RESEARCH rec. 5): document, don't backfill.** `forks` and `size_kb` arrive only when a scan's search
results refresh a row. Rows that left the search window keep scoring without them. Do not add a per-row
`gh api repos/` call (the token is invalid today, and anonymous calls are limited to 60/h).

Measured on the live registry (530 rows, 2026-12-19, no row has `forks` yet): 110 flagged before, 136 after. All 14
HTML wave rows are flagged, none of Part 1's 44 no-language cluster rows is lost, and `morluto/rea` 1,
`LaurieWired/GhidraMCP` 0, `huami1314/Facet` 0, `anomalyco/tear` 0 are unchanged. Forks measured 2026-12-19 for
these sentinels are 120625, 1363, 98 and 64, all far above 1 %. This is for information only and is not a criterion.

### Fixture 2: `tests/fixtures/registry_wave.json` (new file; `registry_sample.json` is not touched)

Copy these 21 rows **verbatim** from `D:\factory\registry.json`. Then apply the edits in the last column. These are
the values measured with the GitHub API on 2026-12-19: `forks_count` and `size`. If a live row's `stars` differ from
the table by now, set `stars` to the table value, because the table is the contract. Every row has `periods: ["daily"]`.
Scoring **the wave fixture alone** and scoring **sample ∪ wave** must both give exactly:

| Row | created | language | ★ | edits | score | reasons |
|---|---|---|---:|---|---:|---|
| `NawazHamza/arma4-radar` | 12-18 | HTML | 133 | `forks: 0, size_kb: 299` | 3 | `same-day-cluster`, `no-forks` |
| `Whaaaazzuupppp/aion-2-lenoron-radar-hack` | 12-18 | HTML | 133 | | 2 | `same-day-cluster` |
| `abboumlikdj21-blip/eve-online-venolen-radar` | 12-18 | HTML | 133 | | 2 | `same-day-cluster` |
| `ashu001-001/ai-video-generator` | 12-18 | HTML | 135 | | 2 | `same-day-cluster` |
| `ismaco324/elden-ring-nsfw-mod` | 12-18 | HTML | 133 | | 5 | `same-day-cluster`, `unsafe-keyword` |
| `arkanapatrick/AI-Waifu-Generator` | 12-17 | Python | 502 | `forks: 0, size_kb: 7` | 5 | `same-day-cluster`, `no-forks`, `tiny-no-forks` |
| `anbianpatrick/AI-Manga-Girl-Generator` | 12-17 | Python | 495 | `forks: 1, size_kb: 7` | 5 | `same-day-cluster`, `no-forks`, `tiny-no-forks` |
| `erlansandi76/AI-Futa-Manhwa-Generator` | 12-17 | Python | 500 | | 5 | `same-day-cluster`, `unsafe-keyword` |
| `MemoryRookTunnel/Lossless-Scaling-Desktop` | 12-13 | HTML | 275 | | 2 | `dup-description` |
| `feralsharkprovide/Lossless-Scaling-Desktop` | 12-16 | HTML | 171 | | 2 | `dup-description` |
| `veristack-ai/face-recognition-api-javascript` | 12-08 | JavaScript | 230 | | 0 | (none) |
| `veristack-ai/id-document-verification-api-javascript` | 12-08 | JavaScript | 228 | | 0 | (none) |
| `veristack-ai/synthetic-test-documents-api-javascript` | 12-08 | JavaScript | 227 | | 0 | (none) |
| `veristack-ai/synthetic-test-documents-api-python` | 12-08 | JavaScript | 227 | | 0 | (none) |
| `Linus-Ma/CryptoPerpML` | 12-14 | Python | 89 | `forks: 11` | 0 | (none) |
| `oil-oil/xhs-check` | 12-14 | Python | 89 | `forks: 13` | 0 | (none) |
| `directed-games/charbaby` | 12-14 | Python | 93 | `forks: 20` | 0 | (none) |
| `adiprmx/Muse-Red` | 12-08 | Python | 1 | | 0 | (none) |
| `d3m3nk0/attack-shark-r2-r3-linux` | 12-08 | Python | 1 | | 0 | (none) |
| `wisky3107/awesome-gta-vi-localize` | 12-08 | Python | 1 | | 0 | (none) |
| `wkyzx/binscope-re` | 12-08 | Python | 1 | | 0 | (none) |

Here is why each negative stays clean. `veristack-ai/*` is 4 rows in the band from **one** owner. CryptoPerpML, xhs-check and
charbaby are 89/89/93 Python: 93 is outside the 2 % band, so only 2 rows remain. The 1★ group has 4 owners but is below
the floor. The three with forks are far above 1 %. In sample ∪ wave, every one of the 19 Part 1 rows keeps its Part 1 score.
(The table was produced by running exactly these rules over the copied rows in a throwaway script.)

## Features

1. **Language-aware, drift-tolerant clusters.** The new `spam_clusters` described above. *(G1, G2; RESEARCH rec. 1–2)*
2. **`dup-description` rule.** `dup_descriptions(reg)`, plus the `dup` keyword on `spam_check`, wired into
   `score_registry`. *(G6; rec. 3)*
3. **Store `forks` and `homepage`, and add `no-forks` and `tiny-no-forks`.** Changes to `merge()` and rules 13–14.
   *(G3–G5; rec. 4)*
4. **Fixture 2 and the docs.** Add `registry_wave.json` and a new test module. Update the README rules table and
   `skills/trending-spam-filter/SKILL.md` §1 with the new slugs and the stale-rows note. *(rec. 5)*
5. **Ship Part 1 with it (G7).** The root `factory/scanner.py`, `factory/daemon.py`, `tests/test_scanner.py` and the
   skill are still uncommitted from the first build. They go into this build's commit, together with Part 2.

## Acceptance criteria (Part 2)

All criteria run offline on this machine. "Pytest" means `python -m pytest -q` in this folder. "Root suite" means
`python -m unittest discover -s tests` from the repo root.

1. Install, `python -m ruff check .` and pytest all succeed. Every Part 1 test still passes. The one exception is
   `test_constants`, which is updated only to expect the 3 appended slugs and the new constants.
2. The root suite passes.
3. `list(SPAM_WEIGHTS)` equals the 11 Part 1 slugs in order, followed by `dup-description`, `no-forks` and
   `tiny-no-forks`, with weights 2, 1 and 2. The new constants have the values given above.
4. `score_registry` on `registry_wave.json` alone gives exactly the Fixture 2 table for all 21 rows. It returns 21,
   then 0 on a second run.
5. `score_registry` on `{**sample, **wave}` gives the Fixture 2 table for the 21 wave rows and the Part 1 table for
   the 19 sample rows.
6. HTML wave: after removing `Whaaaazzuupppp/…`, `abboumlikdj21-blip/…` and `ismaco324/…` from the wave fixture,
   the 2 rows left lose `same-day-cluster`: `NawazHamza/arma4-radar` scores 1 (`["no-forks"]`) and
   `ashu001-001/ai-video-generator` scores 0. After setting `ashu001-001/ai-video-generator`'s stars to 137,
   that row loses `same-day-cluster` and the other 4 keep it.
7. Band boundary, using synthetic rows (same day, same language, distinct owners): stars `[100, 101, 103]` form a
   cluster. `[100, 101, 104]` don't, because 104 starts a new run. `[49, 49, 49]` don't (floor), and `[50, 50, 50]` do.
   Three rows at `[200, 200, 200]` from one owner don't. Neither do three rows from 2 owners. Rows with no
   `created_at` never cluster.
8. Language key: three rows with the same day and stars but languages `HTML`, `Python` and `""` form no cluster.
   Three rows with `language` set to `""`, `None` or missing (one each) do form one, because they are the same group.
9. `dup-description`: the two Lossless-Scaling rows fire. If one of them is re-keyed to the other's owner (one owner,
   two repos), neither fires. A shared description of 39 characters after normalisation doesn't fire, and one of 40
   characters does. An empty or missing description never fires. Case and runs of whitespace are ignored
   (`"Foo  Bar"` equals `"foo bar"`).
10. `no-forks` / `tiny-no-forks` boundaries on synthetic rows: `stars=100, forks=0` fires `no-forks`.
    `stars=99, forks=0` doesn't. `stars=1000, forks=10` doesn't, because 1000 < 1000 is false. `stars=1001, forks=10`
    does. A row with no `forks` key fires neither rule. `size_kb=49` with `no-forks` adds `tiny-no-forks`. `size_kb=50`
    or a missing `size_kb` doesn't.
11. `anomalyco/blood` from the sample (2529★, 4 KB) with `forks: 33` added keeps its Part 1 score of 3
    (`no-language`, `tiny-size`): 33 × 100 > 2529.
12. `merge()` with an API object that has `forks_count: 7` and `homepage: "https://x.y"` stores `forks == 7` and
    `homepage == "https://x.y"`. With no `forks_count` key, it stores no `forks`. If the row was stored before with
    `forks: 5`, it keeps 5. `homepage: None` is stored as `""`.
13. `spam_check` is still pure. A deep copy taken before the call equals the entry after it, for a wave row called
    with `cluster=True, dup=True`. `spam_check(name, entry)` with no keywords still works.
14. Scout (same setup as Part 1 AC 16, with `scanner.load` returning the wave fixture and `today=dt.date(2026, 12, 18)`):
    it files no idea, and logs one event that starts with `Scout skipped 8 spam-flagged repo(s): `. With
    `today=dt.date(2026, 12, 19)`, the event says 5.
15. `factory list` on the wave fixture (default view) prints exactly the 11 clean rows. Its last line is
    `hidden: 10 flagged as spam (factory list --all to show)`.
16. `factory/scanner.py` still imports only the stdlib and the `factory` package (Part 1 AC 21 still passes).

## Task list (Shell builds, Sentinel tests)

1. Build `tests/fixtures/registry_wave.json` as described in Fixture 2. Add a `wave` fixture next to `sample` in
   `tests/conftest.py`, together with the expected table.
2. Add the constants and the 3 appended `SPAM_WEIGHTS` entries. Rewrite `spam_clusters`, add `dup_descriptions`, and
   add the `dup` keyword and rules 12–14 to `spam_check`. Update `score_registry`. Keep docstrings short and accurate.
3. Change `merge()`: add `forks` (only when present) and `homepage`.
4. Write `tests/test_wave.py` (AC 3–15) and update `test_constants` (AC 1). Don't change any other Part 1 test.
5. Update the README (rules table, fixture list, stale-rows note) and `skills/trending-spam-filter/SKILL.md` §1.
6. Run ruff and pytest here and the root suite (system Python). When all are green, commit everything: Part 1's
   root files and Part 2.

## Out of scope (reviewer: don't ask for these)

- A `shared-homepage` rule. `homepage` is stored now, but no live row has it yet, so the rule can't be measured.
  It's the next candidate (the waifu family shares `dchai.in/g/github.com/ss`).
- Backfilling `forks`/`size_kb` for old rows, or any per-row `gh api` call.
- A 5 % band, a language-agnostic cluster, or making `no-forks` weight 2 (all measured or judged too loose).
- Changing `tiny-size`, the Part 1 fixture, or any Part 1 expected value.
- Re-scoring or dismissing ideas already in `factory.db`. Opening the PR and fixing `gh auth` (the token is
  invalid), and CI workflow changes.
- Stargazer-account analysis (StarScout-style) and GH Archive data.

---

# Part 1 (first build, still in force)


Owner: **Shell** (Python CLI). Tests: **Sentinel**. Planned by Atlas, 2026-12-19.

### What it does and for whom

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

### Where the code lives (settles the conflict in RESEARCH.md)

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

### The rules (fixed, so the tests are plain comparisons)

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

#### Fixture: `tests/fixtures/registry_sample.json`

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

### Features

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

### Acceptance criteria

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

### Task list (Shell builds, Sentinel writes tests 3–21)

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

### Out of scope (reviewer: don't ask for these)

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
