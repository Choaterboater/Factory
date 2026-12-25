# SPEC: registry-audit

Owner of the plan: Atlas · Builder: next pipeline step · Date: 2026-12-25 · Template: `cli-python` (scaffold already present)

Read `RESEARCH.md` → "Blockers for the build step" first. Every number below was re-measured by Atlas
with a throwaway script on 2026-12-25 against `D:/factory/registry.json` (691 rows).

## What it does and who it is for

`registry-audit` is an offline, read-only Python CLI that loads the factory's `registry.json` (a JSON object
keyed `"owner/name"`), sorts the repos by `created_at`, chains repos whose creation times are no more than
5 s apart into groups, and classifies each group: a **farm** (different owners, different names), a
**transfer** (same name, different owner, identical second), a **rename** (same owner, different name,
identical second) or a **burst** (anything else, reported but not flagged). For each transfer/rename it says
which entry to **keep** and which to **drop**. It prints a short text summary, or full JSON with
`--json`, and never writes to the registry or touches the network. It is for Scout's daily scan (a
zero-API spam check that works while `gh` auth is broken and `spam_score` is empty on every row), for
Atlas's idea queue (stop one repo becoming two "trending" ideas), and for the `factory scan` maintainers,
who will move `audit()` into the scanner once #15/#26 merge.

## Language, framework, how it runs

- Python ≥ 3.11, **stdlib only** at runtime (`argparse`, `json`, `datetime`, `pathlib`). `dependencies = []` stays empty.
- Package `registry_audit` under `src/`, console script `registry-audit` (already wired in `pyproject.toml`).
- Install `python -m pip install -e ".[dev]"` · Lint/build `python -m ruff check . && python -m compileall -q src`
  · Test `python -m pytest -q` · Run `registry-audit check [PATH] [--gap N] [--json]`.
- Cross-platform (`pathlib`, no shell tricks); must pass on Windows here.

## Features

1. **`audit(reg, gap_s=5) -> dict`** in `core.py`: a pure function. No I/O, no module state, does not mutate
   `reg`. Grouping is **single linkage**: sort by (`created_at`, key); a repo joins the current group when its
   gap to the *previous* repo is `<= gap_s` seconds, otherwise it starts a new group. Only groups of ≥ 2
   repos are reported. Parse with `datetime.fromisoformat(s.replace("Z", "+00:00"))`.
   Rows are **skipped** (and counted in `skipped`) when the value is not a dict, the key has no `/`, or
   `created_at` is missing or unparseable.
2. **Classification** of each group, in this order:
   - Within each set of repos sharing the identical `created_at` second, every pair with the same name
     (case-insensitive) and different owners (case-insensitive) is a **transfer**; every pair with the same
     owner and a different name is a **rename**. Each becomes an entry in `duplicates`.
   - Remove repos that are in a duplicate pair. If the remainder has ≥ 2 distinct owners **and** ≥ 2 distinct
     names (lowercased), the group's `kind` is `farm`.
   - Else, if the group contains a duplicate pair, `kind` is that pair's kind (`transfer` or `rename`; if
     both, `transfer`).
   - Else `kind` is `burst`.
   - `keep`/`drop` for a pair: keep the later `first_seen`; tie → later `last_seen`; tie → the key that sorts
     last. Missing `first_seen`/`last_seen` sort as earliest.
3. **Reasons** as `spam_reasons`-style slugs. Every group carries `created-within-<gap>s`,
   `distinct-owners:<n>`, `distinct-names:<n>`. Duplicates carry `same-created-second` plus
   `same-name-different-owner` (transfer) or `same-owner-different-name` (rename). Bursts carry
   `same-owner-burst` when all repos share one owner. Farm groups of exactly 2 repos get
   `"confidence": "weak"` (chance level ≈ 0.6 random pairs per registry); larger farms get `"strong"`;
   non-farm groups get `null`.
4. **CLI `registry-audit check [PATH] [--gap N] [--json]`** in `cli.py`. `PATH` defaults to `registry.json`
   in the current directory. The file is opened read-only. Text output: one header line, then one line per
   group, then one line per duplicate. `--json` prints the report (below) with `"source"` added. Exit codes:
   `0` run succeeded (findings are **not** failures), `2` missing file / invalid JSON / top level not an
   object / negative `--gap` (message on stderr, nothing on stdout), `1` unexpected error. The template's
   `greet` and `report` subcommands and their tests are removed.
5. **Fixtures and tests**: a small hand-made sample from today's real rows, plus the committed 691-row
   snapshot for the acceptance numbers.

### Report shape (JSON)

```json
{
  "source": "tests/fixtures/registry_2026-12-25.json",
  "gap_s": 5,
  "rows": 691,
  "skipped": 0,
  "summary": {"groups": 17, "repos": 61, "farm": 12, "transfer": 3, "rename": 1, "burst": 1, "duplicates": 4},
  "groups": [
    {"kind": "farm", "size": 9, "repos": ["AmberVendorRuminate/btcrecover-Enhanced", "..."],
     "owners": 9, "names": 9, "start": "2026-12-10T23:55:23Z", "end": "2026-12-10T23:55:26Z", "span_s": 3,
     "confidence": "strong", "reasons": ["created-within-5s", "distinct-owners:9", "distinct-names:9"]}
  ],
  "duplicates": [
    {"kind": "transfer", "keep": "adaptyteam/paywall-expert", "drop": "ABurakk/paywall-expert",
     "created_at": "2026-12-24T01:17:11Z", "reasons": ["same-created-second", "same-name-different-owner"]}
  ]
}
```

`audit()` returns the same dict without `"source"`. `repos` within a group are in (`created_at`, key) order;
`groups` are in `start` order; `start`/`end` are written back in the input's own `created_at` string form.
Text header format, exactly: `17 groups / 61 repos: 12 farm, 3 transfer, 1 rename, 1 burst`.

## Fixtures

- **`tests/fixtures/registry_2026-12-25.json` — already created by Atlas, do not regenerate.** It is today's
  691-row `D:/factory/registry.json` trimmed to `created_at`, `first_seen`, `last_seen`, `stars`
  (sha256 `674a7248f3758ce0424634e393f7a42d58bb72aa3d2a38a1cfd4fc49aaebb8aa`, 125,395 bytes). It exists
  because the live file changes every day and the worktree's committed `registry.json` has only 680 rows
  (missing both `paywall-expert` rows → 16 groups, 3 pairs, which would fail acceptance).
- **`tests/fixtures/registry_sample.json` — builder creates** by copying these rows verbatim (all four fields)
  from the snapshot above:
  - the 9 `-Enhanced` repos created `2026-12-10T23:55:23Z`–`23:55:26Z`;
  - `ABurakk/paywall-expert`, `adaptyteam/paywall-expert` (transfer);
  - `wrong-nebula/forma`, `wrong-nebula/sculta` (rename);
  - `xuejiy666-ai/assetcrypt`, `xuejiy666-ai/xuejiyvm` (burst, exactly 5 s apart — tests the `<=` boundary);
  - `TileAreaNurture/Flux-Local-Ai`, `Toothulcompact/Flux-Local-Ai-Portable`, `TopDeliverer/Flux-Local-Ai-Windows`
    (6 s span, only one group under chaining);
  - innocent pair `teee000/Roll-JEPA` (`2026-12-15T02:20:28Z`) and `Valen-Team/open-skydive`
    (`2026-12-15T05:01:15Z`), 2 h 41 m apart.
  That is 20 rows (re-checked with a script). Expected on it: 5 groups / 18 repos: 2 farm, 1 transfer, 1 rename, 1 burst.

## Acceptance criteria

Run from `projects/internal/registry-audit/` in a `.venv` after `python -m pip install -e ".[dev]"`.

1. `python -m ruff check .` exits 0 and `python -m compileall -q src` exits 0.
2. `python -m pytest -q` exits 0, with at least 12 tests, and no test reads `D:/factory/registry.json`,
   the repo-root `registry.json` or the network (grep `tests/` for `D:/` and `registry.json"` outside
   `fixtures/` paths: none).
3. `registry-audit check tests/fixtures/registry_2026-12-25.json --json` exits 0 and its stdout parses as
   JSON with `summary == {"groups": 17, "repos": 61, "farm": 12, "transfer": 3, "rename": 1, "burst": 1, "duplicates": 4}`,
   `rows == 691`, `skipped == 0`, `gap_s == 5`.
4. In that same output, `duplicates` contains exactly these 4 (kind, keep, drop):
   `transfer, nvdriver/nvdriver, QuixiAI/nvdriver` · `rename, wrong-nebula/sculta, wrong-nebula/forma` ·
   `transfer, larpcity/larp, gamingwithhomie/larp` · `transfer, adaptyteam/paywall-expert, ABurakk/paywall-expert`.
5. In that same output, the one `burst` group is exactly `["xuejiy666-ai/assetcrypt", "xuejiy666-ai/xuejiyvm"]`
   with reason `same-owner-burst`; the 13-repo group starting `2026-12-04T00:15:49Z` is a single `farm`
   with `span_s == 22`; the Flux-Local-Ai trio is one `farm` group of size 3 with `span_s == 6`; the
   2-repo farm `["narirysu1971/tallyforge", "specenlahi1972/clearspan"]` has `confidence == "weak"`.
6. `registry-audit check tests/fixtures/registry_2026-12-25.json` (no `--json`) exits 0 and its first stdout
   line is exactly `17 groups / 61 repos: 12 farm, 3 transfer, 1 rename, 1 burst`, followed by ≥ 21 more
   lines (17 groups + 4 duplicates).
7. `registry-audit check tests/fixtures/registry_2026-12-25.json --gap 0 --json` gives `summary.groups == 16`
   and `summary.repos == 34`; `--gap 10` gives `20` and `72`.
8. `registry-audit check tests/fixtures/registry_sample.json --json` gives
   `summary == {"groups": 5, "repos": 18, "farm": 2, "transfer": 1, "rename": 1, "burst": 1, "duplicates": 2}`;
   neither `teee000/Roll-JEPA` nor `Valen-Team/open-skydive` appears anywhere in `groups` or `duplicates`.
9. Read-only: the sha256 and mtime of `tests/fixtures/registry_2026-12-25.json` are identical before and after
   criteria 3–7 (it still matches `674a7248…aebb8aa`). A pytest test also deep-copies the input dict, calls
   `audit()`, and asserts the input equals the copy.
10. `registry-audit check <tmp>/missing.json` exits 2 with an error on stderr and empty stdout; the same for a
    file containing `not json`, a file containing `[1, 2]`, and `--gap -1` on a valid file.
11. Skipping: `audit()` on a dict with one row lacking `created_at`, one with `created_at: "yesterday"`, one key
    without `/`, and one non-dict value, plus two valid rows, returns `skipped == 4` and `rows == 6` without
    raising.
12. Default path: running `registry-audit check --json` with the working directory set to a temp folder holding
    a copy of `registry_sample.json` named `registry.json` gives the same `summary` as criterion 8.
13. `python -m registry_audit check tests/fixtures/registry_sample.json` (from the project folder, after
    install) exits 0 and prints the same header line as `registry-audit check` on that file.
14. `registry-audit --help` lists `check` and does **not** list `greet` or `report`; `tests/test_cli.py` no longer
    references `greet` or `file_report`.
15. The cut-off template description ("…(1) Farm clusters: repos from different own") is replaced with one
    complete sentence in **all four** places: `pyproject.toml` `description`, `src/registry_audit/__init__.py`
    docstring, the argparse `description` in `cli.py`, and the first paragraph of `README.md`. `grep -r "different own\"" .`
    and `grep -rn "different own$" .` find nothing outside `SPEC.md`/`RESEARCH.md`/`.factory/`.
16. `pyproject.toml` `[project].dependencies` is still `[]`, and `src/` imports nothing outside the stdlib
    (no `requests`, `urllib.request`, `http`, `socket`).
17. `README.md` documents `check`, the JSON fields, the exit codes, the keep/drop rule, and notes that the
    worktree's committed 680-row `registry.json` gives 16 groups / 3 duplicates because the `paywall-expert`
    rows aren't committed yet.

## Task list for the builder

1. Create `.venv`, install `-e ".[dev]"`, confirm the scaffold's tests pass before changing anything.
2. Replace `greet`/`file_report` in `core.py` with `audit(reg, gap_s=5)` (features 1–3), plus a small
   `format_text(report) -> str` helper. Keep both pure.
3. Replace the `greet`/`report` subcommands in `cli.py` with `_cmd_check` + `sub.add_parser("check", ...)`
   (feature 4). Read with `Path.read_text(encoding="utf-8")`; never open for writing.
4. Build `tests/fixtures/registry_sample.json` from the snapshot (20 rows listed above). Don't touch
   `registry_2026-12-25.json`.
5. Rewrite `tests/test_cli.py` and add `tests/test_core.py` covering criteria 3–14 (core tests call `audit()`
   directly; CLI tests use `main([...])` with `capsys`, `tmp_path`, `monkeypatch.chdir`).
6. Fix the description in the four places (criterion 15) and rewrite `README.md` (criterion 17).
7. Run lint, compileall and pytest; then run criteria 3–7 and 9 by hand and paste the header line into the
   build notes.

## Out of scope

- Any network or `gh` call, star-history or stargazer checks, `spam_score` fields.
- Writing, fixing or de-duplicating `registry.json` (no `--fix`, no write mode, no output file option).
- Merging into `factory scan` / `factory/scanner.py` (that waits for #15/#26), and any change outside
  `projects/internal/registry-audit/`.
- Same-tree / root-listing farm checks (`same-tree-farm-check` needs the API).
- Tuning the 5 s default or adding statistics beyond the `confidence` field.
- Matching on stable repo `id`/`node_id` (the registry doesn't store them yet).
- Running against the live `D:/factory/registry.json` as a pass/fail criterion; it changes daily. (Optional
  smoke run only.)
