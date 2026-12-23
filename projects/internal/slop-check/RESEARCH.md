# RESEARCH: slop-check

A command-line checker that flags AI-writing clichés in markdown. Usage: `slop-check PATH... [--json] [--max N]`.
Customer: internal. Researched on 2026-12-23 by Scout.

## Read this first (for plan/build)

1. **The collected research is empty.** Every source in `research/SOURCES.md` returned 0 items or failed:
   Reddit 403, Bluesky 403, X and Firecrawl had no keys, and HN, GitHub and Stack Overflow returned 0.
   The query "command line checker flags ai writing" lost the key nouns ("slop", "cliché", "linter").
   Everything below comes from my own web searches, page fetches and the PyPI JSON API on 2026-12-23.
   `gh` auth is broken (token invalid), so I read no GitHub API data. Star counts are from fetched pages.
2. **Licence rule.** `context-dot-dev/slopsans` has no LICENSE file (verified: no LICENSE in the repo
   root, no licence in the GitHub sidebar). Use none of its code, word list or scoring. It is also a
   different kind of product (an OpenType font that underlines clichés), so there is nothing to port anyway.
   Do not copy the lists from unsloppify, defluff or slop-guard either. They are MIT, but the job asks
   for our own list. Write the phrase list from scratch, organised by the *categories* the Wikipedia guide
   describes (that guide is CC BY-SA, so take the categories and not its sentences).
3. **The scaffold still has the template's `greet` and `report` subcommands** (`src/slop_check/cli.py:42,47`,
   `core.py:8,13`). Replace them. The job's usage line has no subcommand (`slop-check PATH...`), so make
   paths the top-level positional arguments and drop the subparsers, or keep `check` as the default.
   Also fix `pyproject.toml` `description` and the README tagline: both are cut off mid-sentence ("It'").

## Who wants this and why

- **People who write docs, READMEs and posts, and don't want to be mistaken for AI.** sloplint's author
  says so directly: "The intent of this tool is to flag AI-isms in human writing to avoid having folks
  think that you might be an AI" ([sloplint on PyPI](https://pypi.org/project/sloplint/)). An NPR story
  from 2026-10-31 describes a ghostwriter who was flagged during client screening and changed how she writes
  ("I miss my em dash"). It also describes Janelle Shane's own 2019 book getting a 98.7% "machine" score
  ([NPR via Michigan Public](https://www.michiganpublic.org/2026-10-31/your-writing-was-flagged-as-ai-what-does-that-actually-mean)).
- **Teams that let agents write docs, changelogs and PR text, and want a cheap gate in CI or pre-commit.**
  defluff pitches itself to exactly this group: "Point it at a changelog, a doc, or an agent's own output … plus a CI
  exit code … No model, no API key" ([defluff](https://pypi.org/project/defluff/)). slop-guard ships as an
  MCP server so an agent can check its own drafts ([slop-guard](https://eric-tramel.github.io/slop-guard)).
  slopscore scores commit and PR text ([slopscore](https://pypi.org/project/slopscore/)).
- **Us.** The factory's agents write RESEARCH.md, README.md, SKILL.md and PR bodies every day. A
  stdlib-only checker we own can run in our CI with no new dependencies or licence questions. That is
  the honest reason to build this when competitors already exist (see below).
- **Wiki and editorial reviewers.** Wikipedia's "Signs of AI writing" field guide (WikiProject AI Cleanup)
  got wide press coverage. It lists promotional and inflated wording ("stands as a testament", "rich
  cultural heritage") and says that no single sign proves AI authorship
  ([TechCrunch](https://techcrunch.com/2025/11/20/the-best-guide-to-spotting-ai-writing-comes-from-wikipedia/),
  [The Decoder](https://the-decoder.com/heres-how-to-spot-ai-writing-according-to-wikipedia-editors/)).

## Top pain points and feature requests

| # | Pain point / request | Evidence |
|---|---|---|
| 1 | **False positives on normal human style, especially the em dash.** Writers resent losing it, and HN commenters worry about their own em dashes being flagged. | [NPR](https://www.michiganpublic.org/2026-10-31/your-writing-was-flagged-as-ai-what-does-that-actually-mean); [HN "ai;dr" thread](https://news.ycombinator.com/item?id=46991394); [Rolling Stone](https://www.rollingstone.com/culture/culture-features/chatgpt-hypen-em-dash-ai-writing-1235314945/); [Optimizely](https://www.optimizely.com/field-notes/articles/in-defense-of-the-em-dash-and-everything-else-on-this-ai-tell-trial) |
| 2 | **Single words don't prove anything; density does.** Wikipedia's guide says to look for several signs together. Detector vendors say an em dash or one word alone isn't evidence. | [The Decoder](https://the-decoder.com/heres-how-to-spot-ai-writing-according-to-wikipedia-editors/); [NPR](https://www.michiganpublic.org/2026-10-31/your-writing-was-flagged-as-ai-what-does-that-actually-mean) |
| 3 | **Context matters: some words are fine in some fields or dialects.** "Delve" is ordinary Nigerian English. Vale ai-tells rules carry notes like "Disable this rule for finance prose." | [ruben.substack "delve"](https://ruben.substack.com/p/delve); [Vale ai-tells](https://vale.sh/explorer/ai-tells) |
| 4 | **Rule-based tools miss new slop and flag choices the author meant to keep**, so an escape hatch is needed. | [slop-guard notes](https://eric-tramel.github.io/slop-guard) |
| 5 | **Structural tells matter as much as words**: "not X, but Y", rule-of-three lists, staccato sentences, summary capstones. Tools that only use word lists miss them. unsloppify's CLI leaves structure to an LLM skill. | [dslop](https://github.com/aaazzam/dslop); [Vale ai-tells](https://vale.sh/explorer/ai-tells); [unsloppify](https://pypi.org/project/unsloppify/) |
| 6 | **CI-friendly output**: exit codes, JSON, GitHub annotations, pre-commit hooks. All serious competitors offer at least two of these. | [unsloppify](https://pypi.org/project/unsloppify/) (`--format text,json,github`, exit 0/1/2); [defluff](https://pypi.org/project/defluff/) (`--json`, score); [slop-guard](https://pypi.org/project/slop-guard/) (`--json`, `--threshold`) |
| 7 | **Markdown awareness.** None of the competitor pages I read say they skip fenced code, inline code, front matter or URLs. Vale does this because it parses markup. For a tool aimed at READMEs, flagging `leverage` inside a code sample is noise. | Gap found by reading the [unsloppify](https://pypi.org/project/unsloppify/), [dslop](https://github.com/aaazzam/dslop) and [defluff](https://pypi.org/project/defluff/) docs; unverified for tools whose pages I couldn't load |

## Existing tools

| Tool | What it is | Strengths | Weaknesses (for our use) |
|---|---|---|---|
| [unsloppify](https://github.com/petems/unsloppify) 0.1.1, MIT, Py≥3.11 | Markdown prose linter: punctuation, banned phrases, `--fix` | `--format text/json/github`; exit 0/1/2; `--severity`; custom rules YAML; pre-commit hook; Claude Code plugin | Alpha (May 2026). Structural patterns only through an LLM skill. No count budget. Code-block handling not documented. Strict about em dashes by design. |
| [defluff](https://pypi.org/project/defluff/) 0.1.2, MIT, Py≥3.10 | Deterministic phrase list (~130 patterns, 5 weighted categories), score 0–1 | `--json`, CI exit code, stable score, per-project custom lexicons, MCP server, Homebrew | Runtime dependencies: typer, pyahocorasick, filelock. Phrase list only, no structure. |
| [slop-guard](https://pypi.org/project/slop-guard/) 0.5.0, MIT, Py≥3.11 | 24 rules / 200+ heuristics, score 0–100 with band and advice | `--json`, `--threshold`, `--counts`, `-q`, stdin and inline text, MCP-first | Pins `mcp==1.26.0` as a runtime dependency. A score is harder to act on than a list of findings. |
| [dslop](https://github.com/aaazzam/dslop), Apache-2.0, Rust through PyPI | Phrase lists plus structural rules (contrastive, three-beat, aphorism, summary-capstone) plus statistics (sentence-length CV, kurtosis) | Richest structural rule set; per-rule toggles in `dslop.toml`; stdin; pre-commit | 8 stars, 7 commits. No documented JSON output. Some rules are aggressive (`banned-negation` flags every "not"). |
| [Vale](https://vale.sh) + [ai-tells](https://vale.sh/explorer/ai-tells) v1.37.0 | Markup-aware prose linter plus a 134-rule style package | Mature, understands markup, per-rule severity, 510K downloads, fast | Needs the Vale binary, `.vale.ini` and `vale sync`. All 134 rules are errors by default, which is noisy. The explorer itself reports "3 of 137 rules have a defect". |
| [sloplint](https://pypi.org/project/sloplint/) 0.11.0 | Markdown AI-prose linter with `--fix`, based on WP:AI writing | Simple; says plainly it is for humans | Docs are only a few lines; no licence in the PyPI metadata; no JSON documented. |
| [slopless](https://socket.dev/npm/package/slopless) (npm) | textlint preset, 50+ rules in 7 families | Rules cover structure and rhetoric | Node/textlint ecosystem. npm page returned 403, so details are unverified. |
| [slopsans](https://github.com/context-dot-dev/slopsans) (217★) | OpenType font that underlines clichés as you type, plus an optional model scorer | The idea behind this job | **No licence, so do not use it.** Not a CLI. |

**My read:** this space is crowded and young. Every tool is from 2026 and most have under 200 stars. Nobody owns
it yet, but there's no gap a new public tool would fill. Our version is worth building as an **internal CI gate
with zero dependencies, that understands markdown and works on a budget**. It is not worth building as another general slop linter.

## Recommendations (what slop-check must do)

1. **Parse markdown before matching, using only the stdlib.** Skip fenced code (``` and ~~~), indented code
   blocks, inline `code`, YAML/TOML front matter, HTML comments, link URLs and autolinks, while keeping the
   original line and column numbers. Keep link text and headings in scope. This is the one gap the competitors
   leave open, and it matters for READMEs and SKILL.md files full of code. Test it with a fixture where every
   cliché sits inside code and the expected result is 0 findings.
2. **Report findings, not a magic score, and make `--max N` the budget.** Each finding should be
   `path:line:col: rule-id: matched text (suggestion)`. Exit 0 when total findings ≤ N (default 0), 1 when over,
   2 on a usage error or an unreadable path, matching the AGENTS.md contract. `--json` should print
   `{"files":[{"path", "findings":[{"line","col","rule","category","match","suggestion"}]}], "total", "max", "ok"}`
   on stdout. Errors go to stderr. A budget answers pain point 2 (density over single hits) without an opaque
   score, and it lets us adopt the tool on existing docs gradually.
3. **Write our own small, original, categorised phrase list in a plain data module**, around 60–100 entries, each with
   a category and a short plain-English suggestion. Suggested categories, taken from the Wikipedia guide's
   *themes*: inflated vocabulary, promotional or puffery phrases, signposting and filler, sycophantic or chat
   leftovers ("I hope this helps", "Great question"), hedging stacks, and empty closers ("In conclusion",
   "Ultimately"). Use whole-word, case-insensitive matching with `re` and word boundaries. Don't copy any
   competitor's list. Add a provenance comment in the module saying the list is original.
4. **Keep risky rules off by default or as warnings.** The em dash and rule-of-three are exactly what human writers
   complain about being flagged for (pain point 1). Ship them as opt-in (`--strict`, or a separate `--rules`
   selection) or as warnings that don't count toward `--max`. Of the structural checks, ship only
   "not X, but Y" / "it's not X, it's Y" in v1, because a regex can catch it reliably.
5. **Give users escape hatches.** Support an inline `<!-- slop-check: ignore -->` for the next line (or
   `ignore-line`) and an `--ignore WORD` option you can repeat, so that a deliberate "delve" or a field term
   like "robust" in statistics doesn't fail CI (pain points 3 and 4). A config file can wait until later.
6. **Handle files the way CI expects.** Accept files and directories, recurse into `*.md` and `*.markdown` with `pathlib`,
   read with `encoding="utf-8", errors="replace"`, accept `-` for stdin, and sort output so it doesn't vary
   across Linux and Windows. GitHub annotation output (`--format github`) is a cheap later addition,
   because unsloppify shows it is valued. Leave it out of v1 unless it costs under about 20 lines.

**Out of scope for v1:** auto-fix (a rewrite changes meaning, as the [Medium essay](https://medium.com/@jakeorlowitz/delving-into-the-load-bearing-tapestry-of-ais-overused-words-a2a0024cee9a)
warns), statistical metrics such as sentence-length variance, an MCP server, and any model-based scoring.

## Sources I opened or queried

[unsloppify (PyPI)](https://pypi.org/project/unsloppify/) ·
[defluff (PyPI JSON API)](https://pypi.org/pypi/defluff/json) ·
[sloplint (PyPI JSON API)](https://pypi.org/pypi/sloplint/json) ·
[slop-guard (PyPI JSON API)](https://pypi.org/pypi/slop-guard/json) ·
[dslop](https://github.com/aaazzam/dslop) ·
[Vale ai-tells](https://vale.sh/explorer/ai-tells) ·
[slopsans](https://github.com/context-dot-dev/slopsans) ·
[NPR, 2026-10-31](https://www.michiganpublic.org/2026-10-31/your-writing-was-flagged-as-ai-what-does-that-actually-mean) ·
[HN ai;dr thread](https://news.ycombinator.com/item?id=46991394) ·
[TechCrunch on the Wikipedia guide](https://techcrunch.com/2025/11/20/the-best-guide-to-spotting-ai-writing-comes-from-wikipedia/).
I couldn't load the slopless (npm 403) or defluff/sloplint HTML pages (bot challenge). Their details come
from search snippets or the PyPI JSON API and are marked as such above.
