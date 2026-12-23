# SPEC: slop-check

Planned by Atlas on 2026-12-23. Based on `RESEARCH.md` (Scout, 2026-12-23); there is no REVERSE.md.
Template: `cli-python` (scaffold already present; plan builds on it).

## What it is and who it is for

`slop-check` is a stdlib-only Python command-line tool that scans markdown files for AI-writing clichés
("delve into", "rich tapestry", "I hope this helps", "it's not X, it's Y") and reports each hit as
`path:line:col: rule-id: match (suggestion)`. It understands markdown well enough to ignore code, front
matter, HTML comments and URLs, and it works on a budget (`--max N`): it exits 0 while the total number of
findings is at or under N and 1 when it is over. It is for the factory itself first: our agents write
README.md, RESEARCH.md, SKILL.md and PR text every day, and we want a cheap check with no
dependencies or licence questions that we own and can run in pre-commit or CI. It is also for any human writer who doesn't want
their docs to read as machine-written. It is inspired only by the *idea* behind `context-dot-dev/slopsans`;
that repo has no licence, so none of its code, word list or scoring is used (RESEARCH "Read this first" #2).

## Language, framework, how it runs

- Python >= 3.11, **stdlib only at runtime** (`argparse`, `re`, `json`, `pathlib`, `dataclasses`). Dev: pytest, ruff.
- Package `slop_check` in `src/`, console script `slop-check` (already wired in `pyproject.toml`).
- Usage: `slop-check PATH... [--json] [--max N] [--ignore WORD]... [--strict] [--list-rules]`
  (no subcommand: paths are top-level positionals, as the job's usage line says; RESEARCH "Read this first" #3).
- Commands (from `.factory/project.json`): install `python -m pip install -e ".[dev]"`,
  build `python -m ruff check . && python -m compileall -q src`, test `python -m pytest -q`, run `slop-check --help`.

## Features

### F1. Markdown-aware text extraction (RESEARCH pain point 7, recommendation 1)
A pure function `mask_markdown(text: str) -> str` that returns a string **of exactly the same length and the
same line breaks**, with every character that is out of scope replaced by a space. Because offsets don't
move, line and column numbers for findings are the original ones. Out of scope:
- YAML (`---`) or TOML (`+++`) front matter, only when it starts on line 1 and has a closing fence line.
- Fenced code blocks opened by 3+ backticks or 3+ tildes (optionally indented up to 3 spaces), up to a closing
  fence of the same character with at least the same length, or to end of file if it is never closed.
- Indented code blocks: lines indented by 4+ spaces or a tab **that follow a blank line or another indented
  code line** and are not inside a list. Simplification allowed: treat a 4-space-indented line as code only
  when the previous non-masked line is blank or is itself indented code.
- Inline code spans (`` `x` `` and ``` ``x`` ```, matching backtick run lengths).
- HTML comments `<!-- ... -->`, including multi-line ones (directives are read *before* masking, see F4).
- Link and image destinations: the `(url "title")` part of `[text](url)` / `![alt](url)`, reference
  definitions `[id]: url`, autolinks `<https://...>`, and bare `http(s)://` URLs.
- **Kept in scope:** headings, link text, image alt text, list items, block quotes, table cells, emphasis.

### F2. Original, categorised rule list (recommendation 3)
A data module `src/slop_check/rules.py` with **60–100 original entries**, each a frozen dataclass
`Rule(id, category, pattern, suggestion, default_on=True)`. `id` is kebab-case and unique (e.g. `delve`,
`rich-tapestry`, `hope-this-helps`). Categories (themes only, taken from the Wikipedia guide; no sentences
copied): `inflated-vocabulary`, `puffery`, `signposting`, `chat-leftover`, `hedging`, `empty-closer`,
`structure`. The module starts with a provenance comment: the list was written for this project, and no entries were
copied from slopsans, unsloppify, defluff, slop-guard, Vale ai-tells or Wikipedia.
- Phrases are matched case-insensitively and on whole words: build each regex with `\b` boundaries, and let
  whitespace inside a phrase match `\s+` so a phrase wrapped across a line break is still found.
  Inflections may be written into the pattern (`delv(?:e|es|ed|ing)`).
- One structural rule ships on by default: `not-x-but-y`, covering "it's not X, it's Y" / "it isn't X, it's Y" /
  "not just X, but Y" within one sentence (recommendation 4).
- **Opt-in only (`default_on=False`, enabled by `--strict`):** `em-dash` (the `—` character) and
  `rule-of-three` (any simple regex for "X, Y, and Z" adjective triplets is acceptable). Writers resent being
  flagged for these (pain point 1), so they never count in the default run.

### F3. Scanner and findings (recommendation 2)
Pure function `check_text(text: str, rules, ignore: set[str]) -> list[Finding]`, where
`Finding(line, col, rule, category, match, suggestion)`, `line` and `col` are 1-based, and `col` counts Unicode
characters, not bytes. Findings are sorted by `(line, col, rule)`. When two rules match overlapping spans, both are reported (keep it simple and
deterministic). `check_paths(paths) -> (results, errors)` expands each path:
- a file is checked whatever its extension;
- a directory is searched recursively for `*.md` and `*.markdown` (case-insensitive suffix), skipping any directory
  whose name starts with `.` (e.g. `.git`, `.venv`) and `node_modules`;
- `-` means read stdin and report the path as `<stdin>`.
Files are read with `encoding="utf-8", errors="replace"`, and a leading BOM is removed so columns stay right. Files are
reported in sorted POSIX-style relative-as-given order (`Path.as_posix()`), so output is identical on Linux
and Windows.

### F4. Escape hatches (pain points 3 and 4, recommendation 5)
- `<!-- slop-check: ignore-line -->` on a line suppresses findings on **that same line**.
- `<!-- slop-check: ignore-next-line -->` suppresses findings on the **next line**.
- `<!-- slop-check: off -->` … `<!-- slop-check: on -->` suppresses a region.
- `--ignore WORD` can be repeated and takes a **rule id** or a **matched phrase** (case-insensitive). Either
  way, those findings are dropped.
Directives are found by a regex on the raw text before masking; the spacing inside the comment is flexible.

### F5. CLI output, budget, exit codes (recommendation 2, pain point 6)
- Human output (stdout): one line per finding, `path:line:col: rule-id: match (suggestion)`, then a summary
  line `N finding(s) in M file(s); max K: OK|FAIL`.
- `--json` (stdout, nothing else on stdout):
  `{"files":[{"path":str,"findings":[{"line","col","rule","category","match","suggestion"}]}],
  "total":int, "max":int, "ok":bool}`. Every file that was scanned is listed, including those with 0 findings.
- `--max N` (int >= 0, default 0). Exit **0** when `total <= max`, **1** when over, **2** for a usage error
  (argparse error, negative `--max`) or when any path is missing or unreadable. The error goes to stderr as
  `error: <path>: <reason>`; the other paths are still scanned and reported, but the exit code stays 2.
- `--list-rules` prints `id  category  default_on  suggestion` for every rule and exits 0. No paths are needed.
- `--version` keeps working (the CI smoke step uses it).
- **Windows output safety (measured on this PC 2026-12-23):** with cp1252 stdout through a pipe and no
  `PYTHONIOENCODING`, `print('\u2192')` raises `UnicodeEncodeError` (rc 1). `main()` must therefore call
  `stream.reconfigure(errors="replace")` on `sys.stdout` and `sys.stderr` when the stream has a `reconfigure`
  attribute (pytest's capture streams may not, so guard with `getattr`). Handlers return exit codes; they don't
  call `sys.exit`.

## Acceptance criteria

Run everything from `projects/internal/slop-check/` after `python -m pip install -e ".[dev]"`.

1. `python -m ruff check .` exits 0 and `python -m compileall -q src` exits 0.
2. `python -m pytest -q` exits 0 with **at least 25 tests**, and none are skipped or xfailed.
3. The template's `greet` and `report` commands and their tests are gone: `grep -rn "greet\|file_report" src tests`
   finds nothing. `pyproject.toml` `description`, the package docstring, the argparse `description` and the README
   tagline are each one complete sentence (none ends in "It'").
4. `pyproject.toml` `[project].dependencies` is still `[]`.
5. `slop-check --version` prints `slop-check 0.1.0` and exits 0. `slop-check --help` lists `--json`, `--max`,
   `--ignore`, `--strict` and `--list-rules`.
6. `slop-check --list-rules` exits 0 and prints between 60 and 100 rules. A test asserts that every rule id is
   unique and kebab-case, every category is one of the 7 in F2, every suggestion is non-empty, and that
   `em-dash` and `rule-of-three` have `default_on=False`.
7. `src/slop_check/rules.py` begins with a provenance comment that says the list is original and names
   slopsans as an idea-only inspiration with no licence.
8. A file containing `We will delve into the rich tapestry of options.` on line 3 produces findings for
   `delve` at `3:9` and rule `rich-tapestry` (pattern `rich\s+tapestr(?:y|ies)`) at `3:24`, the column of
   `rich` (columns 1-based, checked with `str.find`). Both appear in human and `--json` output.
9. Matching is case-insensitive and on whole words: `DELVE` is flagged; `delvery` and `tapestryish` are not.
   A phrase split across a line break (`rich\ntapestry`) is flagged at the position of `rich`.
10. **Code-masking fixture:** `tests/fixtures/all_in_code.md` puts at least 5 different flagged phrases inside
    front matter, a ``` fence, a ~~~ fence, an indented code block, inline code, an HTML comment, a link URL
    and an autolink. `slop-check tests/fixtures/all_in_code.md` reports **0 findings** and exits 0.
11. Phrases in a heading, in link text (`[delve here](https://x.y)`) and in a list item **are** flagged.
12. `mask_markdown(s)` returns a string of the same length as `s`, with `\n` at the same indexes, for every
    fixture in `tests/fixtures/` (tested).
13. A file `x.md` with 3 findings: `slop-check x.md` exits 1; `slop-check x.md --max 3` exits 0;
    `slop-check x.md --max 2` exits 1; `--max -1` exits 2 with a message on stderr.
14. `slop-check x.md --json` prints JSON that `json.loads` accepts, with exactly the keys
    `files,total,max,ok`, and each finding has exactly `line,col,rule,category,match,suggestion`. stderr is empty.
15. A missing path: `slop-check nope.md good.md` exits 2, prints `error: nope.md: ...` on stderr, and
    still reports `good.md` on stdout.
16. A directory argument picks up `a.md`, `sub/b.MARKDOWN` and skips `notes.txt`, `.hidden/c.md` and
    `node_modules/d.md`. The file order in the output is the same on every run and uses `/` separators.
17. `-` reads stdin (`main(["-"])` with `monkeypatch.setattr("sys.stdin", io.StringIO(...))`) and reports the
    path as `<stdin>`.
18. Escape hatches: `ignore-line` drops findings on its own line only; `ignore-next-line` drops findings on the
    following line only; an `off`/`on` region drops everything between them; `--ignore delve` (rule id) and
    `--ignore "rich tapestry"` (phrase) each drop their findings. Each case has its own test.
19. `not-x-but-y`: `It's not a bug, it's a feature.` and `It isn't fast, it's instant.` are flagged;
    `This is not a bug.` is not.
20. `—` and `rule-of-three` triplets are **not** flagged by default and **are** flagged with `--strict`.
21. A UTF-8 file starting with a BOM, whose first line is `delve`, reports `1:1`. A file with invalid UTF-8 bytes
    is scanned without crashing.
22. A test calls `main()` with `sys.stdout` replaced by `io.TextIOWrapper(io.BytesIO(), encoding="cp1252")`
    on a file whose flagged line contains `→`. It returns 1 (one finding) and raises no `UnicodeEncodeError`.
23. Running `slop-check SPEC.md README.md --max 1000` from the project folder exits 0 (smoke test on our own docs; it must not
    crash).

## Builder task list

1. Delete `greet`/`file_report` from `core.py`, `cli.py` and `tests/test_cli.py`. Fix the cut-off description in
   `pyproject.toml`, `__init__.py`, the argparse parser and README (AC 3).
2. Write `src/slop_check/rules.py`: the `Rule` dataclass, the provenance comment, and 60–100 original entries across
   the 7 categories, with `em-dash` and `rule-of-three` off by default (F2; AC 6, 7).
3. Write `src/slop_check/markdown.py` with `mask_markdown` and a directive parser (F1, F4; AC 10–12, 18).
4. In `core.py`, write `Finding`, `check_text` and `check_paths`, with path expansion, stdin, BOM and sorting
   (F3; AC 8, 9, 16, 17, 19–21).
5. Rewrite `cli.py` as a single parser with top-level `paths` (`nargs="*"`, required unless `--list-rules`),
   `--json`, `--max`, `--ignore` (`action="append"`), `--strict`, `--list-rules` and `--version`. Add the
   stream `reconfigure` guard (F5; AC 5, 13–15, 22).
6. Add fixtures under `tests/fixtures/` and tests in `tests/test_core.py`, `tests/test_markdown.py` and
   `tests/test_cli.py` (25 or more in total). Drive the CLI through `main([...])` with `capsys` and `tmp_path`.
7. Update README: usage, exit codes, JSON shape, directives and the rule categories. Then run AC 1, 2 and 23.

## Out of scope (don't ask for these)

- Auto-fix or rewriting text.
- Any score (0–1, 0–100) beyond the finding count and `--max`.
- Statistical checks (sentence-length variance, burstiness) or any model or LLM scoring.
- A config file (`slop-check.toml`), per-project lexicons, or rule severities beyond on/off.
- `--format github` annotations, a pre-commit hook definition, an MCP server.
- Non-markdown formats (rst, html, docx) and full CommonMark conformance. The masking rules in F1 are the contract.
- Wiring slop-check into the factory's own CI or the other projects' docs.
