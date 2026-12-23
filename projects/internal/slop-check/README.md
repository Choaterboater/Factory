# slop-check

A command-line checker that flags AI-writing clichés in markdown files.

Customer: **internal** · Template: `cli-python` · Python >= 3.11, standard library only at runtime.

It reports phrases like `delve into`, `rich tapestry`, `I hope this helps` and the
`it's not X, it's Y` construction as `path:line:col: rule-id: match (suggestion)`. It skips code,
front matter, HTML comments and URLs, so a code sample that calls `leverage()` is not a finding.

The idea came from context-dot-dev/slopsans. That repo has no licence, so none of its code, word
list or scoring is used: the rule list in `src/slop_check/rules.py` was written for this project.

## Install

```sh
python -m venv .venv
. .venv/bin/activate            # Windows: .venv\Scripts\activate
python -m pip install -e ".[dev]"
```

## Run

```sh
slop-check README.md docs/              # files and/or directories
slop-check docs/ --max 5                # allow up to 5 findings before failing
slop-check docs/ --json                 # machine-readable output on stdout
cat draft.md | slop-check -             # read stdin (reported as <stdin>)
slop-check docs/ --ignore delve --ignore "in conclusion"
slop-check docs/ --strict               # also run the opt-in rules
slop-check --list-rules                 # id, category, on/off, suggestion
```

Without installing: `python -m slop_check README.md` from `src/`.

A directory is searched recursively for `*.md` and `*.markdown` (any case). Directories whose names
start with `.` and `node_modules` are skipped. A file named directly is checked whatever its extension.
Files are listed in sorted order with `/` separators on every OS.

### Exit codes

| Code | Meaning |
|------|---------|
| 0 | total findings <= `--max` (default 0) |
| 1 | total findings > `--max` |
| 2 | usage error (for example `--max -1`), or a path is missing or unreadable (`error: <path>: <reason>` on stderr; the other paths are still scanned) |

### Output

Human output, one line per finding, then a summary:

```text
notes.md:3:9: delve: delve (explore, look at, or just start)
notes.md:3:24: rich-tapestry: rich tapestry (name the actual mix of things)
2 finding(s) in 1 file(s); max 0: FAIL
```

`--json` prints a single document and nothing else on stdout. Every scanned file is listed, including
clean ones:

```json
{
  "files": [
    {"path": "notes.md", "findings": [
      {"line": 3, "col": 9, "rule": "delve", "category": "inflated-vocabulary",
       "match": "delve", "suggestion": "explore, look at, or just start"}
    ]}
  ],
  "total": 1,
  "max": 0,
  "ok": false
}
```

Lines and columns are 1-based, and columns count characters, not bytes.

### What is skipped

Front matter (`---` or `+++` on line 1, with a closing fence), fenced code (backticks or tildes),
indented code blocks, inline code spans, HTML comments, link and image destinations, reference
definitions, autolinks and bare `http(s)://` / `www.` URLs. Headings, link text, image alt text,
lists, quotes and tables are checked.

### Directives

Put these HTML comments in the markdown to silence findings on purpose:

| Directive | Effect |
|-----------|--------|
| `<!-- slop-check: ignore-line -->` | drop findings on the same line |
| `<!-- slop-check: ignore-next-line -->` | drop findings on the next line |
| `<!-- slop-check: off -->` ... `<!-- slop-check: on -->` | drop findings in the region (an unclosed `off` runs to the end of the file) |

Directives inside code (like the ones in this table) do nothing. `--ignore WORD` takes a rule id
(`delve`) or a matched phrase (`"rich tapestry"`), case-insensitive, and can be repeated.

### Rule categories

96 rules in 7 categories; `slop-check --list-rules` prints them all.

| Category | What it catches |
|----------|-----------------|
| `inflated-vocabulary` | grand words where a plain one works |
| `puffery` | promotional praise with no evidence behind it |
| `signposting` | announcing what the text is about to do |
| `chat-leftover` | chatbot residue pasted into a document |
| `hedging` | qualifiers that dodge a claim |
| `empty-closer` | summary endings that add nothing |
| `structure` | sentence shapes such as `not X, but Y` |

`em-dash` and `rule-of-three` are off by default (plenty of human writers use both) and run only with
`--strict`.

## Test

| Task | Command |
|------|---------|
| Lint | `python -m ruff check .` |
| Build check | `python -m compileall -q src` |
| Test | `python -m pytest -q` |
| Acceptance tests only | `python -m pytest -q tests/test_acceptance.py` |

Result on 2026-12-23 (Windows 11, Python 3.14, new venv, `PYTHONIOENCODING` unset): ruff clean,
compileall exit 0, **90 passed**, none skipped or xfailed. Of those, 53 are the builder's tests
(`test_core.py` 20, `test_cli.py` 17, `test_markdown.py` 16) and 37 are Sentinel's
`test_acceptance.py`. The install gate in GATES.md shows 53 because it ran before that file was
added. The acceptance tests start the installed `slop-check` script in a subprocess, so run the
install step first.

CI is `.github/workflows/internal-slop-check.yml` in the repository root. It runs install, lint,
test and `slop-check --version` on Ubuntu and Windows with Python 3.12. It had not run when this
README was written; the pull request will be its first run.

## What testing and review found

- **TESTS.md (Sentinel): PASS.** All 23 acceptance criteria in SPEC.md have at least one test.
  Sentinel also checked that the cp1252 stdout guard really matters: without it, a path containing
  `→` crashes the human output with `UnicodeEncodeError`. With it, the line prints as `?arrow.md:...`.
  If you need exact paths, use `--json`, which escapes non-ASCII text and loses nothing.
- **REVIEW.md (Sentinel): no bugs on the input the spec covers.** A run over every markdown file in the
  factory repo gave exit 0 and no stderr. Every finding was in slop-check's own docs, which quote the
  clichés as examples.

Known limitations (from REVIEW.md "Later"; not fixed in this version):

1. An unreadable subdirectory inside a directory you pass is skipped silently. It does not print an
   `error:` line or exit 2 (`os.walk` is called without `onerror`).
2. A code fence indented 4 or more spaces is still treated as a fence (markdown allows at most 3).
   After a text line it can mask prose until the fence closes.
3. In `rules.py`, every space in a pattern is turned into `\s+`, including spaces inside a character
   class or `{m, n}`. No current rule has one. Keep it in mind when you add rules.
4. `not-x-but-y` also flags text that *quotes* the pattern (SPEC.md and RESEARCH.md here). Wrap that
   text in a directive or in inline code.
5. CI tests only Python 3.12, although `requires-python` is `>=3.11`.
6. An `off` directive with no matching `on` silences the rest of the file (this is noted in the table above).

## Layout

```text
src/slop_check/cli.py       # argparse wiring, output, exit codes
src/slop_check/core.py      # check_text / check_paths (pure logic)
src/slop_check/markdown.py  # mask_markdown and directive parsing
src/slop_check/rules.py     # the original rule list
tests/                      # pytest, with markdown fixtures in tests/fixtures/
```
