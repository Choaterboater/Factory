# SPEC: fix the search words for "Learn from trending repo" research

## What it does and for whom

Scout's daily job (`daemon.scout_job`) researches one new idea a day, and most new ideas look like `Learn from trending repo <owner>/<name>: <description>`. At the moment `research.topic()` turns these into queries like `learn trending wrong nebula sculta 1`. Those queries match nothing on any source: HN, GitHub and Stack Overflow all returned 0 for idea-24 (RESEARCH.md §1). On top of that, the daemon never passes `repo=`, so the trigger repo's own issues are never fetched, and they are the best evidence available (RESEARCH.md §2: 30 issues each for sculta, rea and iDroid). This job changes `topic()` to build the query from the repo name plus a few description words, and makes the daemon pass the repo to `research.collect`. It is for Scout and for every pipeline job that starts from a trending idea's research folder. The user is the customer.

## Where the code lives

This is a change to the factory itself, not a new app. The project folder `projects/internal/fix-search-words-learn/` only holds RESEARCH.md, `research/` and this SPEC. The builder edits these files at the repo root (`D:\factory\worktrees\internal-fix-search-words-learn`):

- `factory/research.py`
- `factory/daemon.py`
- `tests/test_idea_research.py`

No other files change. Language: Python 3 (standard library only), as the factory already uses. Tests are `unittest.TestCase` classes, because CI runs `python -m unittest discover -s tests` (RESEARCH.md, "Existing tools"). pytest also collects them locally.

Commands, run from the repo root:

- Focused tests: `python -m pytest -q tests/test_idea_research.py`
- Full suite: `python -m unittest discover -s tests` (baseline on 2026-12-19: 152 tests, OK, 1 skipped, about 30 s)

## Features

### F1. `research.trending_repo(text)` helper
Returns `"owner/name"` when `text` (after `.strip()`) matches `^Learn from trending repo ([\w.-]+)/([\w.-]+)(?::\s*(.*))?$`, with a case-insensitive prefix and DOTALL. Otherwise it returns `None`. The colon and description are optional. Both `topic()` and the daemon use this one regex. *(RESEARCH.md recommendation 2: the daemon and `topic()` share the parse.)*

### F2. A trending branch in `topic()`
When `trending_repo(key)` matches, `topic()` returns its own query and never falls through to the generic path. The rules are exact, so the tests are not judgement calls:

1. **Name words**: split the repo *name* (not the owner) on `-`, `_` and `.`, lowercase it, and drop empty parts. Keep them in order and keep at most 5. *(§3: "put the name first", "leave out the owner".)*
2. **Description tokens**: lowercase the description, then take the runs of `[a-z0-9]+` in order. So `pure-Rust` → `pure`, `rust`; `1.2` → `1`, `2`; `#1` → `1`; `You're` → `you`, `re`; `3D` → `3d`.
3. **Drop** a token if it is any of the following:
   - in the existing `STOP` set
   - only digits (`^\d+$`)
   - a size unit in `{"kb", "mb", "gb", "tb"}`
   - one character long
   - in a new filler set `FILLER = {"you", "re", "is", "it", "its", "are", "be", "we", "our", "own", "us"}`
   - equal to one of the name words or owner words (the owner is split the same way as the name)
   - a repeat of a token that is already kept

   Tokens that mix letters and digits, such as `3d`, are kept. *(§3: "drop numbers and units", "keep `3d`".)*
4. **Query** = the name words, then description tokens up to **3** of them, with **5 words** in total at most. Join with single spaces. *(§3: "2–3 description words, not 6 total".)*
5. The result never contains `learn`, `trending`, `repo`, `from`, or any owner word (unless that word is also a name word).

Expected outputs on the live idea texts (the inputs are copied exactly from `factory.db`, see AC 2):

| id | input text (start) | `topic()` |
|---|---|---|
| 24 | `Learn from trending repo wrong-nebula/sculta: A 1.2 MB pure-Rust 3D modeling engine for AI agents, …` | `sculta pure rust 3d` |
| 23 | `Learn from trending repo morluto/rea: Reverse engineer anything, Reimagine everything. …` | `rea reverse engineer anything` |
| 18 | `Learn from trending repo walidboulanouar/freefall: The #1 open-source alternative to OpenAI Skydive. …` | `freefall open source alternative` |
| 11 | `Learn from trending repo 51bodila/all-uncensored-ai: Your own uncensored AI on your computer or phone. …` | `all uncensored ai computer phone` |
| 5 | `Learn from trending repo RitOnchain/awesome-claude-trading: Curated list of awesome Claude trading resources.` | `awesome claude trading curated list` |
| 1 | `Learn from trending repo tiann/iDroid: Open an app. You're in iOS.` | `idroid open ios` |

Worked example for id 11: the name words are `all uncensored ai` (3). The description tokens are `your`(STOP) `own`(FILLER) `uncensored`(name) `ai`(name) `on`(STOP) `your`(STOP) `computer` `or`(STOP) `phone` … That leaves room for 2 more words, so the query is `computer phone`, giving `all uncensored ai computer phone`.

Worked example for id 1: the tokens are `open` `an`(STOP) `app`(STOP) `you`(FILLER) `re`(FILLER) `in`(STOP) `ios`, which gives `idroid open ios`.

### F3. The daemon passes `repo=`
In `scout_job`, call `research.collect(..., repo=_meta(idea).get("repo") or research.trending_repo(idea["text"]), ...)`. Ideas that are not trending ideas pass `repo=None`. Keep the existing `get=research_get` behaviour. *(RESEARCH.md §2: `meta.repo` is already stored, and parsing the text is only the fallback.)*

### F4. Tests that never touch the network
Add tests to `tests/test_idea_research.py` for F1–F3 (see the AC list). The `collect` test stubs `get`, and the daemon tests mock `research.collect`. No test makes a real HTTP call.

## Acceptance criteria

The tester runs these from the repo root.

1. `python -m pytest -q tests/test_idea_research.py` passes, with at least 10 more tests than the 10 that pass today (so ≥ 20).
2. `TopicTest` includes the six rows of the F2 table, using the full live texts below as inputs, and each one asserts the exact expected string:
   - 24: `Learn from trending repo wrong-nebula/sculta: A 1.2 MB pure-Rust 3D modeling engine for AI agents, an independent alternative to headless Blender: B-rep modeling, CLI, and MCP server`
   - 23: `Learn from trending repo morluto/rea: Reverse engineer anything, Reimagine everything. RE anything from app behavior down to native binaries. Discord: https://discord.gg/reatools`
   - 18: `Learn from trending repo walidboulanouar/freefall: The #1 open-source alternative to OpenAI Skydive. Talk, it clicks. Voice + screen agent for macOS that works with any model.`
   - 11: `Learn from trending repo 51bodila/all-uncensored-ai: Your own uncensored AI on your computer or phone. One command checks your device, picks the best ranked model, installs and tunes it in Ollama. Fre`
   - 5: `Learn from trending repo RitOnchain/awesome-claude-trading: Curated list of awesome Claude trading resources.`
   - 1: `Learn from trending repo tiann/iDroid: Open an app. You're in iOS.`
3. For every input in AC 2, a test asserts that the first word of `topic()` is the first name word, that it has at most 5 words, and that no word is `learn`, `trending`, an owner word, or digits only.
4. `topic("Learn from trending repo owner/my-tool:")` == `"my tool"` and `topic("Learn from trending repo owner/my-tool")` == `"my tool"` (no description, with and without the colon).
5. `trending_repo` returns `"wrong-nebula/sculta"` for the idea-24 text, `"owner/my-tool"` for both inputs in AC 4, and `None` for `"Weather MCP server"`, `"repo:nexu-io/opengame"` and `"**Build the spam filter.** reasons: x"`.
6. The six existing `TopicTest` tests still pass unchanged (the generic path's behaviour is the same).
7. A `collect` test with a stub `get(url, data=None, headers=None)` records URLs. The stub returns `{"items": []}` for URLs containing `/search/` and `[]` otherwise. It calls `research.collect("sculta", <tmpdir>, sources=["github"], repo="wrong-nebula/sculta", get=stub)` and asserts that a recorded URL contains `/repos/wrong-nebula/sculta/issues` and that the result is `{"github": "0 items"}`. Run without `repo`, the same test asserts that no recorded URL contains `/issues`.
8. A daemon test adds `state.add_idea(conn, <idea-24 text>, source="trending", repo="wrong-nebula/sculta")`, runs `scout_job` with `research.collect` mocked, and asserts that the captured topic is `"sculta pure rust 3d"` and the captured `repo` kwarg is `"wrong-nebula/sculta"`.
9. A daemon test adds a trending-text idea **without** `repo` in meta (`state.add_idea(conn, "Learn from trending repo tiann/iDroid: Open an app. You're in iOS.", source="trending")`) and asserts that the captured `repo` is `"tiann/iDroid"` (the text fallback).
10. A daemon test with a plain idea (`"Weather MCP server"`) asserts that the captured `repo` is `None`, and that the existing `test_scout_researches_each_idea_once` / `test_scout_skips_held_ideas` still pass.
11. `python -m unittest discover -s tests` reports OK (≥ 162 tests, 0 failures, 0 errors), which shows the new tests are visible to the CI runner and nothing else broke.
12. `git diff --stat main` lists only `factory/research.py`, `factory/daemon.py`, `tests/test_idea_research.py` and files under `projects/internal/fix-search-words-learn/`.
13. No test makes a real network call. Every `collect` or `scout_job` call in the new tests passes a stub `get` or patches `research.collect`, which the tester can check by reading the code. `research.http` is never called. The tester checks this by running the focused file with `research.http` patched to raise, or by `grep`ping the new tests for `get=` / `mock.patch.object(research, "collect"`.

## Task list for the builder

1. In `factory/research.py`, add the `TRENDING` regex, `trending_repo(text)` and the `FILLER`/units sets. Add the trending branch at the top of `topic()`, following F2 rules 1–5 exactly. Update `topic()`'s docstring.
2. In `factory/daemon.py` `scout_job`, compute `repo` as in F3 and pass `repo=repo` to `research.collect`.
3. In `tests/test_idea_research.py`, add the AC 2–5 cases to `TopicTest`, a new `CollectTest` for AC 7, and the AC 8–10 cases to `IdeaJobsTest`. Change the `scout()` helper so it also captures `k.get("repo")` (for example, return a list of `(topic, repo)` pairs, or add a second list), and keep the existing assertions working.
4. Run AC 1 and AC 11. Optionally, as a non-blocking check, run `topic()` over all live ideas and do one live `collect` for idea-24 with `sources=["hackernews","github"]`. RESEARCH.md expects HN ≥ 1 and GitHub ≥ 30. Report what came back, but this check is not a criterion.

## Out of scope

- The bold-title/backtick bug in `topic()` (ideas 19 and 16, RESEARCH.md §4). Don't touch the generic path.
- Tuning queries for Stack Overflow, Reddit or Bluesky, and the Reddit/Bluesky 403s.
- GitHub rate limits and `GITHUB_TOKEN` handling.
- Re-running research for ideas that already have a `research` folder in meta, or backfilling old folders.
- Changing `research.github()` or `collect()` (the issues fetch already works when `repo` is given).
- Any live-network test, or any criterion that depends on live API hit counts.
