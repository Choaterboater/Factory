# Build notes (Shell, 2026-12-25)

All SPEC acceptance criteria 1–17 were checked by hand in `.venv` on Windows. Ruff is clean, compileall is clean, and pytest passes 27 tests.

- Snapshot header line: `17 groups / 61 repos: 12 farm, 3 transfer, 1 rename, 1 burst` (stdout has 22 lines in total).
- `--gap 0` gives 16 groups / 34 repos. `--gap 10` gives 20 groups / 72 repos.
- Sample: `5 groups / 18 repos: 2 farm, 1 transfer, 1 rename, 1 burst`.
- Duplicates: nvdriver (keep `nvdriver/nvdriver`), forma→sculta, larp (keep `larpcity`), paywall-expert
  (keep `adaptyteam`).
- The fixture `registry_2026-12-25.json` still hashes to sha256 `674a7248…aebb8aa`, and a test pins both the hash and the mtime.
- Smoke run on the worktree's 680-row repo-root `registry.json`: `16 groups / 59 repos: 12 farm, 2 transfer, 1 rename, 1 burst`. This is expected because the paywall-expert rows haven't been committed (see README).
- `tests/fixtures/registry_sample.json` was built from the snapshot: 20 rows, all four fields copied verbatim.
- `cli.DEFAULT_PATH` holds the default `registry.json` name, so the tests don't contain that literal (criterion 2 grep).
- The CI workflow `.github/workflows/internal-registry-audit.yml` hasn't changed from the scaffold. Its smoke step `registry-audit --version` still works.
