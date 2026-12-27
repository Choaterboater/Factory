PASS

# TESTS: ai-history (Sentinel, 2026-12-27)

Checked against SPEC.md. My acceptance tests are in `tests/test_acceptance.py`, one test per criterion (`test_cNN_*`).
Most use the shared `root`/`db`/`run`/`indexed` fixtures. Criteria 3, 5, 10, 11, 12, 21, 22 and 27 run the
installed `ai-history.exe` console script in a subprocess, so the real entry point, its exit codes and the
stdout/stderr split are tested end to end, not only `cli.main()`. I did not change any app code.

## Gates (rerun with the project's `.venv`)

- install `python -m pip install -e ".[dev]"`: exit 0
- build `python -m ruff check . && python -m compileall -q src`: `All checks passed!`, exit 0
- test `python -m pytest -q`: **82 passed** in 18.8 s (51 builder + 31 acceptance)

## Criteria

| # | Criterion | Result | Test |
|---|---|---|---|
| 1 | Template files gone; deps `[]`, no fastapi/uvicorn; `[project.scripts]` entry | PASS | c01 |
| 2 | ruff, compileall, pytest exit 0 | PASS | c02 + gates |
| 3 | `ai-history --help` and `python -m ... --help` list all 4 commands | PASS | c03 (subprocess, both) |
| 4 | Fixture files unchanged, sha256/sizes match, no extra files | PASS | c04. The fixture is still untracked on this branch, so there is no `git diff` to check; the hash and size test stands in for it |
| 5 | Fresh index JSON exactly equal to the spec | PASS | c05 (console script, dict equality) |
| 6 | Second run: 0 indexed / 4 unchanged / `{}` / 11 | PASS | c06 |
| 7 | Append `ocelot sighting`: 1/3/12, 1 hit S4 | PASS | c07 |
| 8 | mtime +10 s only: 1/3/11, no duplicates | PASS | c08 |
| 9 | Delete S2/S3 file: 3 seen / 1 missing / 11, walrus `source_missing` true; restore: 0 missing, 1 indexed, false | PASS | c09 |
| 10 | Read-only snapshot (path, size, mtime_ns, sha256, dirs) identical after index/ask/timeline/files | PASS | c10 (subprocess) |
| 11 | DB at `<root>/index.db` and `<root>/C--proj-beta/x.db`: exit 2, `inside`, no file | PASS | c11 |
| 12 | Missing DB: exit 1, `ai-history index` in stderr, DB not created | PASS | c12 |
| 13 | FTS5 check with a stub raising `OperationalError` gives `SQLite FTS5 is not available` | PASS | c13 |
| 14 | 200 files x 250 lines: cold 200 indexed, warm 200 unchanged in < 3 s | PASS | c14 |
| 15 | `ask zebra` returns {S1,S2}, user, not sidechain; exact hit key set | PASS | c15 |
| 16 | 3 / 3 / 5 hits for the subagent/role switches | PASS | c16 |
| 17 | quokka / mongoose / frobnicate return `[]`, exit 0 | PASS | c17 |
| 18 | entrypoint / project / since / exclude flag / exclude env filters | PASS | c18 |
| 19 | `zebra parser` ANDed: 1 hit S1 | PASS | c19 |
| 20 | `pangolin`: `[pangolin]` in snippet, ≤ 300 chars | PASS | c20 |
| 21 | `resume` format; S1 line exact; human output contains it | PASS | c21 |
| 22 | `"zebra` default: 2 hits; `--raw`: exit 2, one stderr line, no Traceback | PASS | c22 |
| 23 | Timeline order S1..S4 and all listed fields | PASS | c23 |
| 24 | `timeline beta` gives [S2,S3]; `ALPHA` gives [S1]; no match gives `[]`, exit 0 | PASS | c24 |
| 25 | `files 11111111`: order, tools, counts, first_seen, bash 1, note | PASS | c25 |
| 26 | Empty files for S2; `deadbeef` exit 1; ambiguous `abcd` exit 1, both ids on stderr | PASS | c26 |
| 27 | Every `--json` command prints exactly one JSON document; stderr empty on success; stdout empty on errors | PASS | c27 (subprocess, 17 commands + 3 error paths) |

## Planted-bug check (temp copy, `PYTHONPATH=<copy>/src`)

7 of 10 planted bugs were caught: re-parsing files that are marked missing ignored, sidechain filter removed, quote doubling
removed, `is_inside` reduced to equality, ambiguous-prefix check removed, non-dict JSON accepted,
errors printed to stdout. The 3 survivors cannot change behaviour:
- `status != "missing"` → `True` only re-marks rows that are already missing.
- Title "last wins" in `query._titles`: `parse.py` already keeps one title per (session, kind) per file,
  and c23 ("Deep dive") covers the rule that counts.
- `--since` `>=` → `>`: a full timestamp like `2026-12-05T…` always sorts after the bare date `2026-12-05`.

## Check on real data (read-only, DB in a temp dir; does not block)

`index` against the real `~/.claude/projects`: 1,620 files, cold run **24 s**, warm run **0.36 s**, `bad_lines` 0,
31 other record types counted, no errors. `messages_indexed` = 12,177. A separate stdlib script
applying the spec's text rules counts exactly 12,177, so the indexer neither drops nor duplicates messages.
`ask` and `timeline factory` give sensible results (this session shows up as the newest).

## Notes for review (not failures)

- `--since` compares timestamp strings, so a timestamp with a non-`Z` offset would be compared in local time,
  not UTC. Claude Code writes `Z` timestamps, so this does not matter today.
- `index`'s `missing` reports the total of missing rows in the DB, not only files that went missing in this
  run. That matches criterion 9 as written.
