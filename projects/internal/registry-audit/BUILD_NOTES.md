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

## Release 2: star-pack (2026-12-26, Shell)

- Added `star_packs()` / `format_star_packs()` at the end of `core.py` (append-only; `audit`/`format_text` untouched),
  `--min-group` (+ exit-2 validation next to `--gap`) and the combined output in `cli.py`, `tests/test_star_packs.py`
  (AC 2-14, unit cases 11a-g), and a README "star-pack" section.
- Every SPEC number matched on first run: FIX26 9/102 (8 strong, 1 weak), group order per AC4, 15 of 102 packed repos in
  a 5 s group, 0 of the 13 at 133 stars on 12-26; `--min-group` 4/6/2 -> 15/126, 6/87, 45/192; FIX25 -> 8/89.
- FIX25 has `size_mb` on 0 of 691 rows, so all 8 of its packs are `weak` (missing = not small, per spec). Documented.
- **Not committed** (pipeline rule: the shipper commits). SPEC task 1 / AC2 want `RESEARCH.md`, `SPEC.md` and
  `tests/fixtures/registry_2026-12-26.json` (sha256 fb4ef170...bd5bd, unchanged) committed with this build.
