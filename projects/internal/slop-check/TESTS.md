PASS

# TESTS: slop-check

Tested by Sentinel on 2026-12-23 against SPEC.md (23 acceptance criteria). Windows 11, Python 3.14 venv.
The shell had `PYTHONIOENCODING=utf-8` set. It was unset for every run below, and the subprocess tests
also strip it (and `PYTHONUTF8`) from the child's environment, so stdout is a real cp1252 pipe.

New file: `tests/test_acceptance.py` (40 tests, at least one per criterion). Most of them run the installed
`slop-check` console script in a subprocess. The builder's tests call `main()` in-process, so these cover
the entry point and the real stdout setup that those skip. No app code was changed.

## Build and test runs

```
$ python -m pip install -e ".[dev]"      -> exit 0
$ python -m ruff check .                  -> All checks passed!
$ python -m compileall -q src             -> exit 0
$ python -m pytest -q -rsx
90 passed in 3.14s                        (50 builder + 40 acceptance; 0 skipped, 0 xfailed)
```

## Criteria

| AC | Result | How it was checked |
|----|--------|--------------------|
| 1 ruff + compileall | PASS | `test_ac1_ruff_and_compileall`, plus a manual run |
| 2 pytest ≥ 25, none skipped/xfail | PASS | 90 passed, `-rsx` shows none skipped or xfailed |
| 3 template gone, one-sentence descriptions | PASS | `test_ac3_*`: no `greet`/`file_report` in src/tests; pyproject, package docstring, argparse and README tagline each one sentence ending in `.` |
| 4 no runtime deps | PASS | `test_ac4_*` reads pyproject with `tomllib`: `dependencies == []` |
| 5 `--version` / `--help` | PASS | console script prints `slop-check 0.1.0`; help lists all 5 options |
| 6 `--list-rules` 60–100, table valid | PASS | 96 rules; ids unique and kebab-case, 7 categories, suggestions non-empty, every pattern compiles; only `em-dash` and `rule-of-three` are off |
| 7 provenance comment | PASS | rules.py opens with a `#` comment naming slopsans, "original", "licence" |
| 8 `delve` 3:9, `rich-tapestry` 3:24 | PASS | columns computed with `str.find`, checked in human and `--json` output |
| 9 case-insensitive, whole words, wrapped phrase | PASS | `DELVE` flagged, `delvery`/`tapestryish` not; `rich\ntapestry` and `rich\r\n   tapestry` flagged at `rich` |
| 10 all-in-code fixture → 0 | PASS | fixture holds ≥ 5 distinct default-rule phrases in all 8 required places (checked on the raw text); CLI reports 0, exit 0 |
| 11 heading, link text, list item flagged | PASS | `test_ac11_*` |
| 12 mask keeps length and `\n` indexes | PASS | parametrised over every fixture (incl. CRLF and unclosed fence) |
| 13 `--max` exit codes | PASS | 3 findings: rc 1 / `--max 3` 0 / `--max 2` 1 / `--max -1` 2 with stderr and empty stdout; `--max abc` 2 |
| 14 JSON shape, empty stderr | PASS | exact top-level and finding keys; `ok` flips with `--max 3` |
| 15 missing path | PASS | rc 2, stderr starts `error: nope.md: `, `good.md` still reported (human and JSON) |
| 16 directory walk | PASS | picks `d/a.md`, `d/sub/b.MARKDOWN`; skips `.txt`, `.hidden/`, `node_modules/`; two runs identical; `/` separators, no `\` |
| 17 stdin `-` | PASS | in-process with `StringIO`, and through a real stdin pipe; path is `<stdin>` |
| 18 escape hatches | PASS | separate tests for ignore-line, ignore-next-line, off/on (flexible spacing), `--ignore delve`, `--ignore "rich tapestry"` (matches a phrase wrapped across lines, in mixed case) |
| 19 `not-x-but-y` | PASS | both positives (and the typographic `’` form) flagged; `This is not a bug.` not flagged |
| 20 strict-only rules | PASS | `—` and `quick, clean, and simple`: 0 by default (rc 0), both flagged with `--strict` |
| 21 BOM, invalid UTF-8 | PASS | BOM file → `1:1`; `\xff\xfe` file scanned, finding at `2:4`, no traceback |
| 22 cp1252 stdout | PASS | in-process `TextIOWrapper(BytesIO, cp1252)` → rc 1; **and** a real subprocess pipe with a `→` in the path → rc 1, no `UnicodeEncodeError` |
| 23 smoke on own docs | PASS | `slop-check SPEC.md README.md --max 1000` → rc 0 |

## Extra checks by hand (not criteria)

- **The AC 22 guard matters.** On a real cp1252 pipe with `_safe_streams` patched out, the human output
  raises `UnicodeEncodeError` on `→arrow.md`. With the guard it prints `?arrow.md:1:4: delve ...`, rc 1.
  So the subprocess test does exercise the fix.
- `--json > out.json` keeps non-cp1252 text exactly: `json.dumps` writes `"\u2192arrow.md"`, which reads back as `→arrow.md`.
- Edge probes: an inline code span across a line break is masked; a URL with nested parentheses
  `[x](a(b)c delve)` is masked; `**delve**` in bold is flagged at the right column (12).

## Later (not failures)

- Human output replaces characters that cp1252 can't show with `?` (the `?arrow.md` above). This is the
  behaviour F5 asks for. Anything that needs exact paths should use `--json`.

## For the shipper

The whole project folder and `.github/workflows/internal-slop-check.yml` are untracked. Commit them,
`tests/test_acceptance.py` and this file included, before opening the PR. CI (Linux + Windows) is not
run here, so the workflow is unchecked until the PR runs it.
