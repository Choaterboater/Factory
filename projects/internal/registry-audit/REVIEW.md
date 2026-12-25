PASS

Reviewer: Sentinel · 2026-12-25 · against SPEC.md (17 acceptance criteria)

No blocking problems.

## What I checked

- `python -m ruff check .` passes, `python -m compileall -q src` exits 0, and `python -m pytest -q` gives **49 passed** (local `.venv`, Windows).
- Snapshot sha256 is still `674a7248…aebb8aa` after all runs.
- `registry-audit check tests/fixtures/registry_2026-12-25.json` prints the exact header
  `17 groups / 61 repos: 12 farm, 3 transfer, 1 rename, 1 burst`, then 17 group lines and 4 duplicate lines.
  The keep/drop pairs match criterion 4. The 13-repo farm spans 22 s, the Flux trio is one farm spanning 6 s,
  tallyforge/clearspan is weak, and the xuejiy666-ai burst has 2 repos.
- I regrouped the snapshot with a separate 15-line script (sort, single linkage ≤ 5 s, same-second pairs where
  exactly one of owner/name matches). It gives 17 groups / 61 repos / 4 pairs, the same 4 pairs the CLI reports,
  so the headline numbers don't rely on the package being right.
- Code read against features 1–4:
  - `audit()` is pure and never changes its input.
  - Grouping is single linkage with `<=`, as the spec says.
  - The skip rules match the spec, and `rows` counts all input rows.
  - Classification goes in the spec's order: pairs first, then the farm test on what's left, then transfer
    before rename, then burst.
  - Keep/drop compares first_seen, then last_seen, then key, with missing values sorting earliest.
  - `confidence` and `reasons` are filled in as the spec says.
  - The CLI exits 2 for usage errors and keeps stdout empty when it does, exits 1 through the catch-all guard,
    and only opens the file to read it.
- `src/` imports only the stdlib, and `dependencies = []`. The description is a full sentence in all 4 places.
- The CI workflow `.github/workflows/internal-registry-audit.yml` is path-filtered and runs on ubuntu and
  windows (install, ruff, pytest, smoke test).

## Later

- **Ship note, not a code issue:** the whole project folder and the workflow file are still **untracked**
  (`git diff origin/main...HEAD` is empty). The shipper must `git add projects/internal/registry-audit
  .github/workflows/internal-registry-audit.yml`. `.gitignore` already excludes `.venv/`, the caches and `.factory/`.
- `tests/test_cli.py:94` still contains `assert "greet" not in out`, so a literal reading of criterion 14
  ("no longer references greet") could flag it. It checks that `greet` is gone, so it meets the intent
  (Tester came to the same view).
- `core.py:99` `span_s` uses `int()` on the timedelta, which truncates sub-second spans. The registry stores
  whole-second timestamps, so this doesn't matter today.
- `core.py:56` groups same-second rows with `replace(microsecond=0)` on aware datetimes. Rows with mixed UTC
  offsets for the same instant would still compare equal, which is fine. Naive timestamps are treated as UTC,
  which is an assumption, but the registry only uses `Z`.
- The CI smoke step only runs `--version`. Adding `registry-audit check tests/fixtures/registry_sample.json`
  would test the real command, though pytest already runs it in a subprocess.
- When this moves into `factory scan` (after #15/#26), the scanner should call `audit()` directly, not shell
  out to the CLI.
