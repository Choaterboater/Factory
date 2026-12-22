PASS

# TESTS: `factory sync` (Sentinel, 2026-12-22)

Checked against SPEC.md. Environment: Windows 11, Python 3.14.0, git 2.55.0.windows.2. The shell had
`PYTHONIOENCODING=utf-8` set globally, so I unset it for every run. My CLI tests also strip
`PYTHONIOENCODING` and `PYTHONUTF8` from the subprocess environment.

## Build and suite

- Gates (GATES.md): install, build (`python factory.py sync --help`) and test all exited 0.
- Full suite re-run by me with my tests added: `python -m unittest discover -s tests` gave
  **Ran 199 tests, OK (skipped=1), exit 0**. That's the 181 from the gate plus my 18.
- My acceptance tests are in **`tests/test_sync_acceptance.py`** (new, 18 tests). They're independent of the builder's
  `tests/test_sync.py`. The CLI and git criteria run the real `python factory.py sync` in a subprocess with
  `FACTORY_HOME` pointed at temp dirs or clones, with non-ASCII paths and branch names (`дом-home`, `другой.json`, `wip-ветка`)
  and without the UTF-8 environment variables.
- Mutation check, run on a backup copy of `factory/scanner.py` and confirmed restored with `diff -q`. All four mutants
  were killed by `test_sync_acceptance`: a tie going to remote (3 failures), recipe/build_result always taken from local (1),
  no `checkout -- registry.json` before the fast-forward (2), and no `save(merged)` (5).

## Criteria

| # | Criterion | Result | Evidence |
|---|---|---|---|
| 1 | Suite passes; existing tests untouched | PASS | 199 OK; `git diff main --name-only -- tests` is empty (only new files) |
| 2 | `sync` and its 4 flags in help; `cli.py`/`daemon.py` untouched | PASS | `test_ac2_help_and_cli_daemon_untouched` |
| 3 | Worked-examples table | PASS | `test_ac3_worked_examples` (also a build_result `ran_at` tie, which goes to local's pair) |
| 4 | One-sided keys both ways, plus counts | PASS | `test_ac4_one_sided_both_directions` |
| 5 | min `first_seen` / max `last_seen` with seconds apart; `periods` order | PASS | `test_ac5_min_max_seconds_and_periods` |
| 6 | Local recipe survives remote-newer; no `recipe` key when neither side has one | PASS | `test_ac6_recipe_kept_and_absent` |
| 7 | Idempotent, key-set symmetric, inputs unchanged (7-key fixture) | PASS | `test_ac7_properties` |
| 8 | save/load round-trip, trailing `\n`, sorted, indent 2 | PASS | `test_ac8_save_load_roundtrip` |
| 9 | `--from` union, report lines, byte-stable second run | PASS | `test_ac9_from_union_and_byte_stable` (subprocess) |
| 10 | `--dry-run` writes nothing (bytes, mtime, no backup file) | PASS | `test_ac10_dry_run` |
| 11 | Invalid JSON on either side exits non-zero with no traceback and nothing written | PASS | `test_ac11_invalid_json_either_side` (exit 2) |
| 12 | Git main scenario: fast-forward, `0\t0`, union, no backup left | PASS | `test_ac12_main_scenario` |
| 13 | Other dirty file blocks the fast-forward; exit 0; edit and union kept | PASS | `test_ac13_other_dirty_file_blocks` |
| 14 | Not on main | PASS | `test_ac14_not_on_main` (non-ASCII branch name printed correctly) |
| 15 | `--push` commits only `registry.json` with the right message; second run says "nothing to commit" | PASS | `test_ac15_push` (a separately staged file was not committed and stays staged) |
| 16 | Not a git root: `skipped (not a git checkout root)`, exit 0 | PASS | `test_ac16_not_a_git_root` |
| 17 | Real-data smoke test | PASS | see below |
| 18 | Worktree hygiene after commit | SKIPPED | Nothing is committed yet, and committing is the ship step. Checklist below |

Extra checks beyond the spec, all of which passed: a dirty registry with `main` already up to date gives `already up to date`
and the local key is kept; a missing `--from` file with a Cyrillic name prints a UTF-8 warning and exits 0; a stale
recipe on the newer side does not pair with the other side's `build_result`.

### AC 17: real-data smoke test (by hand)

Run against copies of `D:\factory\registry.json` and `git -C D:\factory show origin/main:registry.json` in a `mktemp -d`:

```
$ FACTORY_HOME=$T python factory.py sync --from $T/remote.json --dry-run | cat
dry run: nothing written
mode: merge-only (--from)
local-only 41, remote-only 32, shared 567 (remote newer 58)
first_seen kept earlier 62, periods unioned 19
registry 640 repos
main: skipped (--from)
rc 0
union 640 608 599          # python one-liner: len(set(L)|set(R)), len(L), len(R)
D:\factory untouched       # git status --short before == after
temp registry unchanged by dry-run
```

I also did a real (non-dry) run on the copy, twice. The second run left the file byte-for-byte identical. Every field
from both sides survived (0 dropped), there are 56 recipes on each side and 56 in the merge, and no `null`s were added.

## For the ship step (AC 18)

Commit these files on `factory/internal-add-factory-sync-merge`:
`factory/scanner.py`, `tests/test_sync.py`, `tests/test_sync_acceptance.py`, `projects/internal/add-factory-sync-merge/`.
Then `git status --short -- factory tests skills scripts` must be empty, or every path it lists must be in
`git diff --name-only main...HEAD`.

## Notes (not failures)

- Feature 5 deviates from the spec's wording: `--push` builds the commit with plumbing (`hash-object`, a temporary index,
  `commit-tree`) instead of `git commit -- registry.json`. The observable results meet AC 15 and are safer, because local
  `main` only moves after a successful push. The README documents this.
- `--dry-run` in git mode still runs `git fetch`, which updates only `origin/main`. This is allowed by the spec (which
  guarantees HEAD, the index and the working tree stay put) and is documented in the README.
- A second sync of real data still reports `first_seen kept earlier 7, periods unioned 2`. That's because those counters
  compare against the raw remote, not against what changed. The file is unchanged; the counters are only informational.
