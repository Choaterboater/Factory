# SPEC: registry-audit, release 2: `star-pack` check

Owner of the plan: Atlas · Builder: next pipeline step · Date: 2026-12-26 · Template: `cli-python` (project already built, release 1 on this branch)

Release 1 (chained 5 s farm/transfer/rename groups) is specified in git history (`git show e17e401:projects/internal/registry-audit/SPEC.md`)
and enforced by the existing `tests/test_acceptance.py`, `test_core.py` and `test_cli.py`. **They must keep passing unchanged.**
Read `RESEARCH.md` → "Blockers for the build step" first.

**Branch:** build on `factory/internal-registry-audit` (this worktree). The project is not on `main` yet: release 1 is unshipped
because of the `gh` 401 error. Don't rebase onto `main` and don't recreate the project.

**Fixture already made:** while planning, Atlas copied the 719-row daemon registry (`D:/factory/registry.json`, mtime 2026-12-26 07:00)
to `tests/fixtures/registry_2026-12-26.json`. Its SHA-256 is
`fb4ef1705739b5be1943faf76430faad5001f20672640bdd2fa92466b7efd5bd`. Every number below comes from that file. The builder must
commit it as it is and must **not** re-copy the live file, which changes every scan. Atlas re-measured every number with a
throwaway prototype, and they match RESEARCH.md.

## What it does and who it is for

`registry-audit check` gets a second, independent check. It groups registry rows by the date part of `first_seen` plus their
exact `stars` value. Any group of `--min-group` (default 5) or more repos is a **star-pack**, a sign that someone bought a
fixed-size pack of stars for a batch of new repos. The group is `strong` when at least 80 % of its repos have `size_mb <= 1`
and `weak` otherwise. This catches packs whose repos were created minutes or hours apart, which the 5-second `created_at`
check can't see. Today's 13 repos at 133★ (first seen 2026-12-26) are an example: none of them is in any 5 s group. The text
output prints the star-pack block after the existing block, and `--json` adds a top-level `star_packs` object. Users: Scout's
daily scan and Atlas's idea filter, which both need a zero-API, offline list of repos to drop or down-rank. The scanner can
port it later.

## Language, framework, how it runs

- Python ≥ 3.11, stdlib only (`dependencies = []` stays empty). Package `registry_audit` under `src/`, console script `registry-audit`.
- Install `python -m pip install -e ".[dev]"` (in `.venv`) · Build `python -m ruff check . && python -m compileall -q src`
  · Test `python -m pytest -q` · Run `registry-audit check [PATH] [--gap N] [--min-group N] [--json]`.
- Cross-platform. Output is **ASCII only** in the new block (write `stars=133`, never `★`, because cp1252 consoles raise `UnicodeEncodeError`).

## Features

1. **`star_packs(reg, min_group=5) -> dict`** in `core.py`. It is pure: no I/O, doesn't mutate `reg`, and is kept separate from `audit()`.
   - A row is **skipped** (counted in this function's own `skipped`) when the value is not a dict, the key is not a `str`
     containing `/`, `first_seen` is not a `str` of length ≥ 10, or `stars` is not an `int` (`bool` counts as not an int).
     A row with no `created_at` is **not** skipped here, because that's `audit()`'s rule, not this one.
   - Group key: `(first_seen[:10], stars)`. Keep groups with `size >= min_group`.
   - `small` = number of members whose `size_mb` is an `int` or `float` (not `bool`) and `<= 1`. A missing or non-numeric
     `size_mb` counts as not small.
   - `confidence = "strong"` iff `small * 5 >= size * 4` (integer math, so exactly 80 % is strong), else `"weak"`.
   - `ValueError` if `min_group < 2`.
2. **Group and report shape** (all keys required, in this order):
   ```json
   {"kind": "star-pack", "first_seen": "2026-12-26", "stars": 133, "size": 13, "small": 13,
    "owners": 13, "confidence": "strong", "repos": ["<sorted(keys)>"],
    "reasons": ["same-first-seen-day", "stars:133", "size<=1mb:13/13"]}
   ```
   `owners` = distinct lowercased owners. `repos` = `sorted()` of the original keys (plain, case-sensitive sort). Groups are sorted
   by `(-size, first_seen, stars)`. Return value:
   `{"min_group": 5, "rows": len(reg), "skipped": n, "summary": {"groups", "repos", "strong", "weak"}, "groups": [...]}`.
3. **`format_star_packs(result) -> str`**: a header line, then one line per group, with no blank lines:
   - header `"{groups} star-packs / {repos} repos: {strong} strong, {weak} weak"`, which is printed even when there are 0 groups
   - group `"star-pack ({confidence}) x{size} {first_seen} stars={stars} small={small}/{size}: {', '.join(repos)}"`
4. **CLI** (`_cmd_check` in `cli.py`): new option `--min-group N` (int, default 5, help text names "star-pack").
   If `N < 2`, print `error: --min-group must be >= 2` on stderr, print nothing on stdout, and exit 2. This check sits next to the
   `--gap` check, before the file is read. Text output = `format_text(report)` **byte for byte as today**, a newline, then
   `format_star_packs(...)`. `--json` = today's object plus a top-level `"star_packs"` key holding the feature-2 result.
   `summary`, `groups` and `duplicates` stay exactly as they are. `audit()` and `format_text()` are **not** modified.
5. **Tests and README**: a new acceptance file `tests/test_star_packs.py` (core and CLI). Add a README section "star-pack"
   covering the rule, `--min-group`, the JSON key, and that it is evidence, not proof: the `weak` 12-repo group at 1 star on
   2026-12-09 is the known false-positive case (the scanner's seed day). Keep every string `test_ac17_readme` requires.

## Acceptance criteria

Run them from `projects/internal/registry-audit` with the `.venv` active. `FIX26` = `tests/fixtures/registry_2026-12-26.json`,
and `FIX25` = `tests/fixtures/registry_2026-12-25.json`.

1. `python -m ruff check .` and `python -m compileall -q src` exit 0. `python -m pytest -q` exits 0, with **every pre-existing
   test unchanged**: `git diff e17e401 -- tests/test_acceptance.py tests/test_core.py tests/test_cli.py` prints nothing.
2. `sha256sum FIX26` (or `Get-FileHash`) gives `fb4ef1705739b5be1943faf76430faad5001f20672640bdd2fa92466b7efd5bd`, the file has
   719 keys, and `git status --short FIX26` shows it is committed (empty output after the build commit).
3. `registry-audit check FIX26 --json` gives `star_packs.summary == {"groups": 9, "repos": 102, "strong": 8, "weak": 1}`,
   `star_packs.min_group == 5` and `star_packs.skipped == 0`.
4. In that JSON, the `(first_seen, stars, size, small, confidence)` tuples of `star_packs.groups`, in order, are exactly:
   ```
   2026-12-21 256 26 26 strong
   2026-12-07 112 14 14 strong
   2026-12-19 133 14 14 strong
   2026-12-26 133 13 13 strong
   2026-12-09   1 12  4 weak
   2026-12-06 112  8  8 strong
   2026-12-04 209  5  5 strong
   2026-12-09   6  5  4 strong
   2026-12-23 513  5  5 strong
   ```
   The `2026-12-09 / 6` row is the 80 % boundary: it must be `strong`.
5. The `2026-12-26 / 133` group's `repos` is exactly:
   `Abhinav00163/slack-daleven, Drakenzxi/camtasia-dakamir, Enzoboq/mathcad-prime, abiboss/fabfilter-saturn-2,
   budimaru/xy-plorer-manager, essamalaa5500-hue/aida64-extreme, janezek1234/nicelabel-cedelen,
   josuepastran080-ux/directory-opus-full, marcoelinsaclemente-cyber/total-commander-x64-custom,
   montalesdennis877-cmd/wonder-share-full, nithishvsbec2023-a11y/3ds-max-mavelin, oluwaphonez/filmora,
   traxprahzz/nolly-x-noralin`. Its `owners` is 13 and its `reasons` is `["same-first-seen-day", "stars:133", "size<=1mb:13/13"]`.
6. **Blind-spot proof:** in the same JSON, none of those 13 repos appears in any `groups[*].repos` of the 5 s check. Across all 9
   packs, exactly 15 of the 102 repos appear in a 5 s group.
7. **5 s check unchanged:** on FIX26 the JSON `summary` is still
   `{"groups": 17, "repos": 61, "farm": 12, "transfer": 3, "rename": 1, "burst": 1, "duplicates": 4}`. The text output's first line
   is `17 groups / 61 repos: 12 farm, 3 transfer, 1 rename, 1 burst`, and its first 22 lines (1 + 17 + 4) equal `format_text(audit(reg))`.
8. Text output on FIX26: line 23 is exactly `9 star-packs / 102 repos: 8 strong, 1 weak`, there are exactly 9 lines after it,
   line 24 starts with `star-pack (strong) x26 2026-12-21 stars=256 small=26/26: EstebanHartman68/solana-security-kit, `,
   and the line for the 1-star group starts with `star-pack (weak) x12 2026-12-09 stars=1 small=4/12: InsideExploit/UhmMenu, `.
   All of stdout is ASCII (`out.isascii()`).
9. `--min-group`: on FIX26, `--min-group 4` gives 15 groups / 126 repos, `--min-group 6` gives 6 / 87 and `--min-group 2` gives 45 / 192.
   On FIX25 the default gives 8 groups / 89 repos.
10. `--min-group 1`, `--min-group 0` and `--min-group -3` each exit 2, print `error: --min-group must be >= 2` on stderr and print
    nothing on stdout. `star_packs(reg, min_group=1)` raises `ValueError`.
11. **Unit tests with made-up rows** (dicts built in the test, not fixture files), each a separate `def test_`:
    a. 4 repos with the same day and stars → 0 groups.
    b. 5 repos with the same day and stars, all `size_mb: 50` → 1 group, `confidence == "weak"`, `small == 0`.
    c. 5 repos with the same stars, 3 first seen on one day and 2 the next day (same `first_seen` time) → 0 groups.
    d. 5 repos, 4 with `size_mb: 1` and 1 with `size_mb: 2` → `strong`. With 3 small and 2 large → `weak`.
    e. 5 repos in a group plus a 6th that would join it but has `stars: "133"` or `stars: true` → group size 5, `skipped == 1`.
       A row with `first_seen` missing is also skipped. A member with no `size_mb` counts as not small.
    f. A row with no `created_at` still joins a star-pack.
    g. `star_packs` doesn't mutate its input (deep-copy compare), and `format_star_packs` on an empty result is exactly
       `0 star-packs / 0 repos: 0 strong, 0 weak`.
12. On `tests/fixtures/registry_sample.json` the JSON star-pack summary is all zeros and the text output ends with the line
    `0 star-packs / 0 repos: 0 strong, 0 weak`. The first line is still `5 groups / 18 repos: 2 farm, 1 transfer, 1 rename, 1 burst`.
13. **Read-only:** FIX26's SHA-256 and mtime are the same before and after `check FIX26 --min-group 3 --json`.
14. `registry-audit check --help` lists `--min-group`. README contains `star-pack`, `--min-group`, `star_packs` and `size_mb`, plus
    every string `test_ac17_readme` already requires.
15. `git diff e17e401 -- src/registry_audit/core.py` adds lines only. No existing line in `audit`, `_classify`, `_duplicates`,
    `_pair` or `format_text` changes (check that the diff has no `-` lines other than the `---` header). No test file contains
    `D:/` or the string `registry.json"`, because AC2 of release 1 forbids reading the live file.

## Task list for the builder

1. `git status --short` must show only `RESEARCH.md`, `SPEC.md` and the new fixture. Commit all three on `factory/internal-registry-audit`.
2. Add `star_packs()` and `format_star_packs()` to the end of `core.py` (features 1–3), each with its own docstring. Leave the module docstring alone so AC 15's "adds lines only" holds.
3. Add `--min-group` and its validation to `cli.py`, and combine the two blocks in `_cmd_check` (feature 4).
4. Write `tests/test_star_packs.py` covering AC 3–13 (drive the CLI through `main([...])` + `capsys`, as AGENTS.md says).
5. Update the README (feature 5, AC 14), then run ruff, compileall and pytest, and check AC 1, 2 and 15 with `git diff`.

## Out of scope

- Changing the 5 s check, its summary or its exact-output tests. Merging star packs into `summary`.
- Merging the same star count across days (112★ on 12-06 and 12-07 stays two groups), or star-count tolerance (±1).
- GitHub API calls, stargazer or lockstep analysis (StarScout-style), and network access of any kind.
- Writing to `registry.json`, a `--fail-on` exit code for findings, or porting the rule into `factory/scanner.py` (separate idea after #26).
- Shipping, opening a PR, and fixing `gh auth` (the user must run `gh auth login`).
