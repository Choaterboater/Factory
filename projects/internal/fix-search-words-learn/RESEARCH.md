# RESEARCH: fix the search words for "Learn from trending repo" research

## research/ was empty, and that is the bug in action

`research/SOURCES.md` for this job shows the topic `fix search words learn trending research`. Hacker News, GitHub and Stack Overflow each returned 0 items. Reddit and Bluesky returned 403, and X and Firecrawl were skipped because no key is set. The collected folder held no evidence, so everything below comes from running `factory/research.py` against the live `factory.db` and the live free APIs on 2026-12-19. Nothing here comes from web posts.

## Who wants this and why

- **Scout (the daemon's `scout_job`)** researches one new idea per day. Five of the nine ideas in `factory.db` are "Learn from trending repo …" rows, so that is most of what it researches. Every such research folder came back nearly empty (table below), so the Scout review task reads nothing useful.
- **Atlas / the build pipeline**: ideas promoted from these rows start with a RESEARCH.md that has no evidence behind it.
- The trigger repo's own issues are the best input for a "learn from" idea: what its users ask for and what breaks. `research.github()` already fetches them, but only when `repo=` is passed, and `daemon.py:392` never passes it.

## Pain points (measured, not quoted)

### 1. `topic()` keeps the boilerplate and the owner, and drops the description

`topic()` on the live ideas (`factory/research.py:27-40`, words capped at 6):

| idea | repo (from `meta.repo`) | current `topic()` |
|---|---|---|
| 24 | wrong-nebula/sculta | `learn trending wrong nebula sculta 1` |
| 23 | morluto/rea | `learn trending morluto rea reverse engineer` |
| 18 | walidboulanouar/freefall | `learn trending walidboulanouar freefall 1 open` |
| 11 | 51bodila/all-uncensored-ai | `learn trending 51bodila all uncensored ai` |
| 5 | RitOnchain/awesome-claude-trading | `learn trending ritonchain awesome claude trading` |
| 1 | tiann/iDroid | `learn trending tiann idroid open you're` |

The words "learn", "trending" and the owner take 3 or 4 of the 6 slots. The `1` comes from "1.2 MB" or "#1". All three free search APIs require every word to match, so these queries match nothing.

Counts in the past research folders (`$FACTORY_HOME/research/idea-*/SOURCES.md`):

- idea-24: HN 0, GitHub 0, SO 0
- idea-18: 0 / 0 / 0
- idea-11: 0 / 3 / 0
- idea-5: 1 / 1 / 0

### 2. The trigger repo's issues are never fetched

`scout_job` calls `research.collect(research.topic(text), out, days=30, [get=])` without `repo=`. Yet `add_idea(..., repo=name)` already stores the repo in `ideas.meta` (`daemon.py` scout_job, `state.add_idea(**meta)`), so the value is available. With `repo="wrong-nebula/sculta"`, `research.github()` returned **30** issues/PRs. With `repo="morluto/rea"` it returned 30, and with `tiann/iDroid` also 30. That is the biggest gain in the job.

### 3. Measured hit counts for candidate queries (30-day window, live APIs)

| query | HN | GitHub | SO | note |
|---|---|---|---|---|
| `learn trending wrong nebula sculta 1` (now) | 0 | 0 | 0 | |
| `sculta` | 6 | 10 | 0 | some HN noise from typo matching ("SultanC") |
| `sculta 3d modeling engine` | 2 | 10 | 0 | both HN hits are the project's own Show HN posts |
| `sculta pure rust 3d` | 2 | 10 | 0 | same two, on topic |
| `freefall open source alternative openai` | 2 | – | – | both on topic |
| `rea` | 40 | – | 0 | pure noise ("reaches", "real") |
| `reverse engineer anything rea` | 18 | – | – | noise: the name comes **last** |
| `rea reverse engineer anything` | 1 | – | – | |
| `morluto rea` | 1 | – | – | |
| `idroid open app ios` | 2 | – | – | weak description, off-topic hits |

What the measurements show:

- **Put the name first.** HN's Algolia search prefix-matches the **last** word. With a short name such as `rea` in last place, it matches "reaches" and "real". With the name first and description words after it, the results stayed on topic.
- **Use 2–3 description words, not 6 total.** Results drop as words are added, because every word must match. Name plus 3 words found the projects' own HN posts. Name plus 5 words would likely find nothing.
- **Drop numbers and units.** `1.2`, `MB` and `#1` have caused zero-hit queries twice (ideas 24 and 18). Keep tokens that mix letters and digits, such as `3d`.
- **Leave out the owner.** `wrong nebula` and `walidboulanouar` match nothing useful and use up slots.
- **The name alone is not enough for short names** (`rea`, 3 letters): HN returned 40 noise hits. Description words are needed to narrow it.
- Stack Overflow returned 0 for every variant, which is expected for brand-new repos. Don't tune the query for SO.

### 4. Side issues seen (out of scope, noted for later)

- The GitHub search API without a token hit `403 rate limit exceeded` after about 10 searches in a minute during this probe. The daemon runs one search a day, so that is fine for the daemon, but tests must never hit the network. `research.github()` reads `GITHUB_TOKEN` only from the environment.
- `topic()` also mangles bold-title ideas that contain backticks or have no closing `**`. Idea-19 became `mmc1, uxrom mmc3 ** dumper \`core`, and idea-16 became `**hold dashboard…`. This is a separate bug. Don't fix it here unless it comes for free.

## Existing tools and code to compare and reuse

- **`research.topic("repo:owner/name")`** already exists and returns just the name (`test_repo_key_uses_repo_name`). It shows the intended behaviour: drop the owner and split the name into words. The new branch should do the same for the name part.
- **`research.github(..., repo)`** already fetches `/repos/{repo}/issues?since=…&state=all&sort=comments` and leaves the trigger repo out of the "similar repos" list. Nothing in research.py needs changing for issues. Only the daemon call is missing `repo=`.
- **`ideas.meta.repo`**: every trending idea already stores `repo`, so the daemon should read `_meta(idea).get("repo")`. Parsing it back out of the text should only be a fallback.
- **Tests:** `tests/test_idea_research.py` has `TopicTest` and `IdeaJobsTest`. Its `scout()` helper mocks `research.collect` with `lambda topic, out, **k`, so it already receives `repo` in `k` and can capture it.
- **The CI runs `python -m unittest discover -s tests -v`** (`.github/workflows/factory.yml:20`), not pytest. New tests must be `unittest.TestCase` methods, or CI will silently skip them. pytest also runs them locally: `python -m pytest -q tests/test_idea_research.py` gives 10 passed now.

## Recommendations for the plan and build steps

1. **Add a "Learn from trending repo" branch in `topic()`.** Match `^Learn from trending repo ([\w.-]+)/([\w.-]+)(?::\s*(.*))?$`. The colon and description are optional, because the text is `.strip()`ped and may end in `name:` or have no colon. Build the query as the name words (split on `-_.`, lowercased), then the first 3 useful description words: drop the existing STOP words, pure numbers and units (`1.2`, `mb`, `#1`), and keep tokens like `3d`. Cap the total at **5 words**, with the name always first. Expected results:
   - idea 24 → `sculta pure rust 3d`
   - idea 18 → `freefall open source alternative`
   - idea 1 → `idroid …`
   - the result must never contain `learn`, `trending` or the owner.
2. **Pass `repo=` in the daemon**: `research.collect(research.topic(text), out, days=30, repo=_meta(idea).get("repo") or <parsed from text>, ...)`. Optionally expose the parse as a small helper (`research.trending_repo(text)` returning `"owner/name"` or `None`) so the daemon and `topic()` share one regex.
3. **Tests (unittest classes, run under pytest too):**
   - `TopicTest`: the six live idea texts above (at least sculta, freefall and rea), asserting the name comes first, at most 5 words, no `learn`, `trending`, owner or bare numbers. Also cover the no-description case `"Learn from trending repo owner/name:"` → `name`, and check that the existing tests still pass.
   - A `collect` test with a stub `get(url, data=None, headers=None)` that records URLs and returns `{"items": []}` for search and `[]` for issues. Call `collect("sculta", tmpdir, sources=["github"], repo="wrong-nebula/sculta", get=stub)` and assert a URL containing `/repos/wrong-nebula/sculta/issues` was requested. Also assert that without `repo` it is not requested.
   - A daemon test that extends `IdeaJobsTest.scout()` to capture `k.get("repo")`. Add an idea via `state.add_idea(conn, "Learn from trending repo wrong-nebula/sculta: A 1.2 MB pure-Rust 3D modeling engine", source="trending", repo="wrong-nebula/sculta")` and assert both the topic and `repo="wrong-nebula/sculta"`. Make sure no test touches the network (stub `get` or `collect`).
4. **Keep the change small**: edit `factory/research.py`, `factory/daemon.py` and `tests/test_idea_research.py` only. The project folder only holds this RESEARCH.md and any notes. Don't fix the bold/backtick bug from §4 unless it falls out naturally.
5. **Optional check after the build:** rerun `topic()` over all live ideas (the 10-line Python in this research). Run `collect` for idea-24 with the real `http` and `sources=["hackernews","github"]`. Expect HN ≥ 1 and GitHub ≥ 30 (similar repos plus own issues), compared with 0 / 0 before.

## Reflection
- The research folder for a "fix the research" job is itself a free reproduction of the bug. Read its SOURCES.md topic line first: here it was the same broken query style.
- Before choosing query words, probe the live free APIs with 5–10 variants (one short Python loop over `research.FETCH`). It showed that word order matters on HN (prefix matching on the last word), which no amount of thinking about the regex would have shown.
- Check which test runner CI uses before recommending tests. Here CI is `unittest discover`, so "test with pytest" has to mean TestCase classes, or the tests silently never run in CI.
