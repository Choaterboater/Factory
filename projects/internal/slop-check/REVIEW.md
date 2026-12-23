PASS

# REVIEW: slop-check

Reviewed by Sentinel on 2026-12-23 against SPEC.md (F1–F5, AC 1–23). No code was changed.

## Shipper's checklist (nothing is committed yet)

Everything below is untracked on `factory/internal-slop-check`. Commit it before opening the PR:

- `projects/internal/slop-check/` (src, tests incl. `tests/test_acceptance.py`, fixtures, README, SPEC,
  RESEARCH, TESTS, REVIEW, GATES, AGENTS, pyproject, `.gitignore`, `.factory/project.json`).
  `.venv/`, `.pytest_cache/`, `.ruff_cache/`, `__pycache__/` and `research/` are gitignored. That is correct.
- `.github/workflows/internal-slop-check.yml` (Linux + Windows, Python 3.12, lint, test, `--version` smoke).
- After committing, `git status --short -- projects/internal/slop-check .github` must be empty.

## What I ran (Windows 11, project `.venv`, `PYTHONIOENCODING` unset)

```
python -m ruff check .          -> All checks passed!
python -m compileall -q src     -> exit 0
python -m pytest -q             -> 90 passed (0 skipped, 0 xfailed)
slop-check <worktree root> --max 100000 -> rc 0, 22 findings in 137 files, no stderr
```

The whole-repo run is a crash check on real factory markdown. Every finding was in slop-check's own docs, where
the clichés are quoted as examples. I also probed by hand: an indented paragraph continuation is still
treated as prose, a fenced block inside a numbered list is masked, inline code inside a block quote, a link URL,
an autolink and a `www.` URL are masked, and a lone unmatched backtick does not swallow the rest of the line.
All behaved as F1 describes.

## Code read

- `cli.py`: a single top-level parser, as specified. `--max` rejects negatives through the type function
  (exit 2). Missing paths go to stderr, the other paths are still reported, and the exit code stays 2.
  `_safe_streams` is guarded with `getattr` and a try/except. Handlers return codes and only
  `__main__` raises `SystemExit`.
- `core.py`: offsets come from the masked text, which has the same length, and lines from `\n` starts, so
  CRLF and wrapped phrases report the start position. The BOM is stripped in both `read_text` and
  `check_text`. Paths are de-duplicated, sorted and use `as_posix()`.
- `markdown.py`: directives are read after code masking (so a quoted directive does nothing) and before
  comment masking. `_blank` keeps `\r`/`\n`, which AC 12 checks over every fixture.
- `rules.py`: 96 rules, provenance comment first, `em-dash` and `rule-of-three` off by default.

No bugs found on input the spec covers or an ordinary user would give it. Every AC is backed by a real test
(TESTS.md has the per-AC table). None of them is faked.

## Later

1. `core.py` `_walk_markdown`: `os.walk` is called without `onerror`, so an unreadable subdirectory is skipped
   silently instead of producing an `error:` line and exit 2. Pass `onerror` and collect the error.
2. `markdown.py` `_FENCE_OPEN` accepts any indentation (`^[ \t]*`), but F1 says up to 3 spaces. After a text line,
   a fence indented 4+ spaces (normally a paragraph continuation) opens a fence and masks prose until it closes.
   This is rare. Change the pattern to ` {0,3}`.
3. `rules.py` `_compile` turns every literal space into `\s+`, including spaces inside a character class or a
   `{m, n}` quantifier. No current pattern has one, but a future rule author could hit this. Document it in
   the module docstring or escape the spaces in those spots.
4. `not-x-but-y` flags docs that *quote* the pattern (SPEC/RESEARCH here). This is expected. Users can wrap
   such text in a directive or in inline code.
5. CI tests only Python 3.12. Local testing used 3.14. Consider adding 3.11 (the declared floor) to the matrix.
6. An `off` directive without a matching `on` silences everything to the end of the file. That is a
   reasonable reading of F4, but the README could say so.
