# factory sync: merge the two `registry.json` writers

The scheduled GitHub job and the local daemon both rewrite `registry.json`, and until now nothing merged
the two. The PC's dirty registry also blocked `git merge --ff-only origin/main`, so local `main` fell behind.
`factory sync` merges `origin/main`'s registry into the local one field by field. When the registry is the
only thing in the way, it also fast-forwards `main`.

> **Shipper warning:** the code lives at the repo root, not in this folder. The factory's automatic ship
> (`github.ship(..., paths=[projects/internal/add-factory-sync-merge, ...])` in `factory/pipeline.py`) runs
> `git add -A <paths>`, so on its own it commits only this folder and **drops the feature**. These four
> paths must all be in the commit on `factory/internal-add-factory-sync-merge`:
> `factory/scanner.py`, `tests/test_sync.py`, `tests/test_sync_acceptance.py`, `projects/internal/add-factory-sync-merge/`.
> Then check: `git status --short -- factory tests skills scripts` is empty, or each path it lists is in
> `git diff --name-only origin/main...HEAD`. As of this README nothing is committed (`git log origin/main..HEAD` is empty).

The code:

- `factory/scanner.py`: `merge_registries()` (a pure function), `cmd_sync()`, and the `sync` subcommand,
  which is registered in `register()`, so `factory/cli.py` is unchanged.
- `tests/test_sync.py`: unit tests for the merge rules, CLI tests, and git tests that run against temporary
  local bare repos (no network).
- `tests/test_sync_acceptance.py`: Sentinel's acceptance tests (18), one per SPEC.md criterion. They run the real
  CLI in a subprocess with non-ASCII paths and branch names.

## Install

Nothing to install. It needs Python 3.11+ (stdlib only) and `git` on PATH. From the repo root:

```
python factory.py sync --help
```

(After `pip install -e .`, `factory sync` works too. Herald checked this in a new, empty venv: `factory sync --help` printed the usage line and exited 0.)

## Run (from the repo root / FACTORY_HOME)

```
python factory.py sync --dry-run          # fetch, merge in memory, print the report; write nothing
python factory.py sync                    # fetch, merge, fast-forward main if safe, write registry.json
python factory.py sync --push             # ...then commit only registry.json and push main (never forced)
python factory.py sync --no-pull          # no fetch/fast-forward; merge with origin/main as already fetched
python factory.py sync --from other.json  # merge another registry file; no git at all
```

| Flag | Effect |
|---|---|
| `--dry-run` | Prints the report. Writes no files and leaves HEAD, the index and the working tree untouched. It still runs `git fetch`, which only updates `origin/main`. |
| `--no-pull` | Merge-only mode. Reads `origin/main:registry.json` as it is, without fetching or fast-forwarding. |
| `--from FILE` | Merge-only mode. The remote side is FILE instead of `origin/main`. |
| `--push` | Git mode only. Commits `registry.json` alone as `factory: sync registry` and pushes `main`. If the push is rejected, it fetches, merges and fast-forwards once more, then retries. |

If the data directory is not the root of a git checkout, sync runs in merge-only mode automatically and
reports `main: skipped (not a git checkout root)`.
Without `--from` there is then no remote side, so sync only re-saves the local registry and prints
`warning: no remote side (not a git checkout root and no --from); registry only re-saved`.

A git worktree counts as a checkout root. `--no-pull --dry-run` against this build's worktree printed
`mode: merge-only (--no-pull)`, `shared 599 (remote newer 0)` and `main: skipped (--no-pull)`, exit 0, and left
`git status`, HEAD and `origin/main` unchanged.

### Merge rules

- A repo on only one side is copied unchanged.
- A repo on both sides:
  - The side with the later `last_seen` is "newer". Local counts as newer on a tie, or when either side has no `last_seen`.
  - Newer wins every snapshot field (`stars` included, because stars can drop). A field that exists on only one side is kept.
  - `first_seen` takes the earlier time, `last_seen` the later, and `periods` is the union (local's order first).
  - `recipe` and `build_result` travel as a pair from one side. That side is the one with the later `build_result.ran_at`, or the only side that has a `build_result`; failing both, it's local's `recipe` if local has one.
- The merge is idempotent: running sync twice leaves the file byte-for-byte the same.

### Safety

- Before git is touched, the merged registry is written to `registry.json.sync-backup`. That file is
  removed only after `registry.json` itself has been written.
- The only git commands that change anything are `fetch`, `checkout HEAD -- registry.json` (and only when
  `main` is behind and that file is dirty), `merge --ff-only`, and the `--push` steps. Sync never uses stash,
  reset, rebase or force.
- `--push` builds the commit with plumbing (`hash-object`, a temporary index, `commit-tree`) and moves local
  `main` only after the push succeeds. Anything else you have staged is never committed, and a rejected push
  leaves `main` where it was.
- Invalid JSON on either side, or a failed fetch with no `origin/main` to fall back on, makes sync exit 2
  without writing anything. A failed fast-forward still writes the merged registry and exits 0; the
  `main:` line gives git's reason.

### Report

The `main:` line reads one of: `fast-forwarded <k> commits`, `already up to date`, `not on main (<branch>)`,
`fast-forward failed: <git's first line>` or `skipped (<reason>)`.

A diverged `main` (local commits as well as new remote commits) shows up as
`fast-forward failed: fatal: Not possible to fast-forward...`. The merged registry is still written.

Real-data smoke test (2026-12-22). It used copies of `D:\factory\registry.json` and
`origin/main:registry.json` in a temp dir:

```
$ FACTORY_HOME=$T python factory.py sync --from $T/remote.json --dry-run
dry run: nothing written
mode: merge-only (--from)
local-only 41, remote-only 32, shared 567 (remote newer 58)
first_seen kept earlier 62, periods unioned 19
registry 640 repos
main: skipped (--from)
```

`len(set(local) | set(remote))` is also 640. `D:\factory` was untouched (`git status --short` was the same
before and after), and a second real run left the file byte-for-byte identical.

Herald re-ran this on 2026-12-22 with fresh copies and got the same six lines. Running it for real twice also
left the file byte-identical, and the second run still prints `first_seen kept earlier 7, periods unioned 2`
(see "Known limitations"). `--from` on a file holding `{bad` printed `sync: ...bad.json is not valid JSON: ...;
nothing written` and exited 2. The SHA-256 of `D:\factory\registry.json` and `factory.db`, and
`git -C D:\factory status --short`, were the same before and after.

## Test

From the repo root:

```
python -m unittest discover -s tests                                        # full suite
python -m unittest tests.test_sync tests.test_sync_acceptance              # just sync: builder's + Sentinel's tests
```

Results, run by Herald on 2026-12-22 (Windows 11, Python 3.14.0, git 2.55.0.windows.2, with `PYTHONIOENCODING` unset):

- Sync tests: **Ran 47 tests, OK** (about 60 s, because the git tests create temporary bare repos; no network).
- Full suite: **Ran 199 tests, OK (skipped=1)**, exit 0 (about 95 s).

The gate in GATES.md reports 181 tests. It ran before Sentinel added `tests/test_sync_acceptance.py` (18 tests),
so it's 181 + 18 = 199. The one skip is `tests/test_templates.py`, which skips itself when the temp dir is inside a
git repository. It has nothing to do with sync.

The factory gate runs the full suite through `.factory/project.json`, which changes to the repo root first.

## What testing and review found

**TESTS.md (Sentinel): PASS.** 17 of 18 acceptance criteria pass. AC 18, worktree hygiene after the commit, is
the ship step (see the warning at the top). A mutation check on `merge_registries`/`cmd_sync` was killed by
the acceptance tests, all four mutants.

**REVIEW.md (Sentinel): PASS.** Its hand test covered the real PC setup: a CRLF dirty registry,
`core.autocrlf=input`, and `main` one commit behind. `sync --push` fast-forwarded and pushed an LF blob holding the
union. Its "Later" items block nothing and are listed below.

## Known limitations

- On Windows, `registry.json` is written with CRLF. `save()` uses `Path.write_text`, and that was true before this
  change. So after a successful sync and push, `git status` still lists `registry.json` as ` M`, but
  `git diff --quiet` returns 0. The fix is `open(..., newline="\n")` in `save()`.
- `--dry-run` in git mode still runs `git fetch origin main`, so `origin/main` can move. Use `--no-pull --dry-run`
  to touch nothing at all.
- The `first_seen kept earlier` and `periods unioned` counters compare against the raw remote, not against what
  changed. A repeat sync shows non-zero counts while the file stays byte-identical.
- After a `--push` retry, the counters and the `main:` line printed are from the first pass.
- The fast-forward uses `git checkout HEAD -- registry.json`, so a *staged* registry edit is unstaged too. Nothing
  is lost, because the merged content is in `registry.json.sync-backup` and is saved afterwards.
- `--push` builds its commit with plumbing rather than `git commit -- registry.json`. This is an intended
  departure from SPEC.md: `main` only moves after the push succeeds.

## Not included (follow-ups)

- Calling `sync` from `daemon.scout_job` before each scan. It's a one-liner, but it waits until the
  uncommitted `daemon.py` edits on `main` are committed.
- Resolving a diverged `main` (local commits plus remote commits). Sync reports it and leaves it alone.
