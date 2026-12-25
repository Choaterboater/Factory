# registry-audit

Offline, read-only CLI that audits a factory registry.json for farm clusters, same-second transfers and same-second renames, and lists each finding with its reasons as JSON or a short text summary.

It uses only the stdlib, makes no network calls, and only ever opens the registry for reading. Customer: `internal`.

## Install

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    Linux/macOS: source .venv/bin/activate
python -m pip install -e ".[dev]"
```

## Run

```bash
registry-audit check                      # ./registry.json, text summary
registry-audit check path/to/registry.json --json
registry-audit check registry.json --gap 10
python -m registry_audit check registry.json   # same thing, without the console script
```

`check [PATH] [--gap N] [--json]`

- `PATH`: a JSON object keyed `"owner/name"` whose rows hold at least `created_at`. Defaults to
  `registry.json` in the current directory.
- `--gap N`: the most seconds allowed between *consecutive* repos (sorted by `created_at`) in one group.
  Default `5`. Grouping is single linkage, so a chain of 3 s steps can span more than `N` seconds.
- `--json`: print the full report instead of the text summary.

Example on the committed snapshot:

```
$ registry-audit check tests/fixtures/registry_2026-12-25.json
17 groups / 61 repos: 12 farm, 3 transfer, 1 rename, 1 burst
transfer x2 2026-11-27T20:42:34Z +0s: QuixiAI/nvdriver, nvdriver/nvdriver
...
transfer: keep adaptyteam/paywall-expert, drop ABurakk/paywall-expert (2026-12-24T01:17:11Z)
```

The text output has a header line, one line per group, and then one line per duplicate pair.

## What it checks

Repos are sorted by (`created_at`, key) and chained into groups. Only groups of two or more repos are
reported. Each group gets one `kind`:

| kind | rule |
|------|------|
| `transfer` / `rename` (duplicate pairs) | Inside a set of repos with the identical `created_at` second: same name, different owner is a **transfer**; same owner, different name is a **rename** (both compared case-insensitively). |
| `farm` | After removing repos that are in a duplicate pair, the rest of the group still has ≥ 2 distinct owners **and** ≥ 2 distinct names. |
| `transfer` / `rename` (group kind) | Not a farm, but the group contains a duplicate pair (`transfer` wins if it has both). |
| `burst` | Anything else, for example one owner creating two repos a few seconds apart. Reported, not flagged. |

**Keep/drop rule** for each transfer/rename pair: keep the entry with the later `first_seen`. If those
tie, keep the later `last_seen`. If those tie too, keep the key that sorts last. A missing
`first_seen`/`last_seen` counts as earliest. The tool only suggests this. It never edits the registry.

A row is skipped (and counted in `skipped`) when its value is not an object, its key has no `/`, or its
`created_at` is missing or unparseable.

## JSON fields

```json
{
  "source": "tests/fixtures/registry_2026-12-25.json",
  "gap_s": 5,
  "rows": 691,
  "skipped": 0,
  "summary": {"groups": 17, "repos": 61, "farm": 12, "transfer": 3, "rename": 1, "burst": 1, "duplicates": 4},
  "groups": [
    {"kind": "farm", "size": 9, "repos": ["AmberVendorRuminate/btcrecover-Enhanced", "..."],
     "owners": 9, "names": 9, "start": "2026-12-10T23:55:23Z", "end": "2026-12-10T23:55:26Z",
     "span_s": 3, "confidence": "strong",
     "reasons": ["created-within-5s", "distinct-owners:9", "distinct-names:9"]}
  ],
  "duplicates": [
    {"kind": "transfer", "keep": "adaptyteam/paywall-expert", "drop": "ABurakk/paywall-expert",
     "created_at": "2026-12-24T01:17:11Z",
     "reasons": ["same-created-second", "same-name-different-owner"]}
  ]
}
```

- `source`: the path as given (CLI only; `audit()` returns everything else).
- `rows`: number of top-level entries. `skipped`: rows that could not be used.
- `summary.repos`: total repos across all groups. `summary.duplicates`: number of pairs.
- `groups[]`: in `start` order, with `repos` in (`created_at`, key) order. `start`/`end` keep the input's
  own `created_at` strings. `owners`/`names` count distinct lowercased values across the whole group.
  `confidence` is `"weak"` for a 2-repo farm (about 0.6 such pairs occur by chance per registry at 5 s),
  `"strong"` for larger farms, and `null` for non-farm groups.
- `reasons`: slugs in `spam_reasons` style. Every group has `created-within-<gap>s`,
  `distinct-owners:<n>` and `distinct-names:<n>`. A burst where every repo has the same owner also gets
  `same-owner-burst`. Duplicates have `same-created-second` plus `same-name-different-owner` (transfer) or
  `same-owner-different-name` (rename).

## Exit codes

| code | meaning |
|------|---------|
| 0 | The audit ran. Findings are **not** failures. |
| 1 | Unexpected error (message on stderr). |
| 2 | Usage or input error: the file is missing, isn't valid JSON, its top level isn't an object, or `--gap` is negative. The message goes to stderr and stdout stays empty. |

## Which registry to run it on

The committed snapshot `tests/fixtures/registry_2026-12-25.json` (691 rows, sha256 `674a7248…aebb8aa`)
gives **17 groups / 61 repos and 4 duplicate pairs**. The worktree's committed repo-root `registry.json`
has only 680 rows. It's missing both `paywall-expert` rows because the daemon's copy hasn't been
committed yet, so on that file the result is **16 groups and 3 duplicates**. That's expected and isn't a bug.

## Test and lint

```bash
python -m ruff check .
python -m compileall -q src
python -m pytest -q
```

The tests use only `tests/fixtures/`: the 691-row snapshot for the acceptance numbers, and
`registry_sample.json` (20 real rows: the nine `-Enhanced` farm repos, the paywall-expert transfer, the
forma/sculta rename, the xuejiy666-ai 5 s burst, the Flux-Local-Ai trio, and an innocent pair created
2 h 41 m apart).

## Results (2026-12-25)

Verified on Windows, Python 3.14.0, in a fresh venv built from a clean copy of this folder
(`python -m pip install -e ".[dev]"`, then the three commands above):

- `ruff check .` → `All checks passed!`; `compileall` → exit 0; `pytest -q` → **49 passed**, none skipped
  (27 in `test_core.py`/`test_cli.py`, 22 in `test_acceptance.py`, which drives the installed console script
  in a subprocess).
- Snapshot: `17 groups / 61 repos: 12 farm, 3 transfer, 1 rename, 1 burst`, and the 4 duplicate pairs
  nvdriver (keep `nvdriver/nvdriver`), forma→sculta (rename), larp (keep `larpcity/larp`) and paywall-expert
  (keep `adaptyteam/paywall-expert`). That meets the acceptance bar of ≥ 17 clusters and 4 transfer/rename pairs.
- Worktree root `registry.json` (680 rows): `16 groups / 59 repos: 12 farm, 2 transfer, 1 rename, 1 burst`,
  as explained above.

**TESTS.md** (Sentinel): all 17 spec criteria pass. Extras: changing the grouping test `<=` to `<` makes 8
acceptance tests fail, and an independent regrouping that doesn't use the package also gets 17 groups / 61 repos.
The ubuntu + windows CI matrix wasn't run locally; it runs on the pull request.

**REVIEW.md** (Sentinel): no blocking problems. Noted for later, none of which affect today's results:

- `tests/test_cli.py:94` asserts `"greet" not in out`. That checks the template command is gone; it isn't a leftover.
- `span_s` truncates sub-second spans with `int()`. The registry only stores whole seconds.
- Naive timestamps are treated as UTC. The registry only uses `Z`.
- The CI smoke step only runs `registry-audit --version`. pytest already runs `check` through the console script.
- When this moves into `factory scan`, call `audit()` directly rather than shelling out to the CLI.

## Reuse

`registry_audit.core.audit(reg: dict, gap_s: int = 5) -> dict` is pure: no I/O, and it doesn't change its
input. It's meant to move into `factory scan` once #15/#26 merge.
`format_text(report) -> str` renders the text summary.
