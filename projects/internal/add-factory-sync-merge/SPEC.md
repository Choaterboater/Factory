# SPEC: `factory sync`, merging the two `registry.json` writers

Atlas, 2026-12-22. Idea #35 (internal). Based on RESEARCH.md (Scout, same day). I checked its claims again today; see "Verified facts".

## What it does and who it is for

The scheduled GitHub job (`.github/workflows/factory.yml`) and the local daemon (`factory/daemon.py` `scout_job`) both rewrite `registry.json`, and nothing ever merges the two. Each side is missing repos the other found: today the PC has 608 repos and `origin/main` has 599. Because the daemon leaves `registry.json` dirty, `git merge --ff-only origin/main` aborts, so the PC's `main` falls behind (4 commits behind today). `factory sync` fetches `origin/main` and merges its `registry.json` into the working copy, field by field. If `registry.json` is the only thing stopping a fast-forward, it fast-forwards `main`, then writes the merged file back. The result is a registry that holds everything from both sides and a `main` that is up to date. It is for the operator, and for Scout, Atlas and Herald, who all read the local registry or `main`.

## Language, framework, how it runs

- Python 3.11+, **stdlib only** (`json`, `subprocess`, `argparse`, `datetime`, `tempfile`). Nothing new to install.
- Code lives in the factory package at the **repo root**, not in this project folder:
  - `factory/scanner.py`: new functions, plus a `sync` subparser added inside `register()`. `factory/cli.py` already calls `scanner.register(sub, include_serve=False)`, so `factory sync` appears **without editing `cli.py`**.
  - `tests/test_sync.py`: new file (stdlib `unittest`; its first import is `import _home`, the same as `tests/test_scanner.py`).
  - `projects/internal/add-factory-sync-merge/README.md`: short usage notes (what it does, its flags, and an example report line).
- Run: `python factory.py sync [--dry-run] [--no-pull] [--from FILE] [--push]`. Also available as `factory sync` when installed.
- Test: `python -m unittest discover -s tests` from the worktree root.

## Verified facts (checked 2026-12-22; build on these, don't re-derive them)

1. In a scratch repo with git 2.55.0.windows.2: a dirty `registry.json` that the incoming commit also changes makes `git merge --ff-only origin/main` exit **1** with "Your local changes to the following files would be overwritten". After `git checkout -- registry.json`, the same command exits **0** and fast-forwards. A dirty file that is **not** `registry.json` still blocks it (exit 1, file left as it was).
2. `git show origin/main:registry.json` exits **128** when the ref is missing (`fatal: invalid object name`) and also when the path is missing (`fatal: path ... does not exist`). Treat any non-zero exit as "no remote side".
3. `factory/cli.py` and `factory/daemon.py` have **uncommitted local edits on `main`**. `factory/scanner.py`, `tests/test_scanner.py` and `tests/_home.py` are clean. **Do not edit `cli.py` or `daemon.py`.**
4. `scanner.REGISTRY` and `scanner.HERE` are module constants computed at import. Tests patch them with `mock.patch.object(scanner, "REGISTRY", ...)`, the same way `tests/test_scanner.py:203` does.
5. `save()` writes `json.dumps(reg, indent=2, sort_keys=True) + "\n"`. Its output is ASCII (`ensure_ascii` is on by default), so adding `encoding="utf-8"` to `load()` and `save()` doesn't change a single byte of output. Make that change. Decode `git show` output as UTF-8 too.
6. Entry fields on disk today: `clone_url created_at description first_seen language last_seen license periods pushed_at size_mb stars stars_per_day topics url capabilities models recipe`. `build_result` (with `ran_at`) is written by `factory build --run`.

## Features

1. **`merge_registries(local, remote) -> (merged, stats)`**: a pure function with no I/O that does not modify its inputs.
2. **`factory sync`**: fetches, reads the remote side, merges, fast-forwards `main` only when it is safe, and always leaves the merged file in place.
3. **A one-screen report**, plus `--dry-run`, which writes nothing and changes no git state.
4. **`--from FILE` / `--no-pull`**: merge without git. If `HERE` is not the root of a git checkout, this is what happens automatically.
5. **Opt-in `--push`** (off by default): commits only `registry.json` and pushes without force, with one retry.

### Merge rules (Feature 1), applied in this order

For each key in `set(local) | set(remote)`:

1. Key on only one side: copy that entry unchanged (a deep copy).
2. Key on both sides: `newer` is the side with the greater `last_seen`. On a **tie, or if either side is missing `last_seen`, `newer` is local.** Then:
   1. Start from a copy of the **older** entry and overlay every field of the **newer** entry. This handles the snapshot fields (`stars`, `stars_per_day`, `description`, `license`, `topics`, `pushed_at`, `size_mb`, `capabilities`, `models`, `language`, `url`, `clone_url`, `created_at`) and any unknown fields: newer wins on a collision, and a field that exists on only one side is kept. **Never take the max of `stars`**, because stars can drop.
   2. `first_seen` = the earlier of the two, compared with `datetime.fromisoformat`. If only one side has it, use that one.
   3. `last_seen` = the later of the two.
   4. `periods` = local's list in its own order, followed by each remote period not already in it.
   5. `recipe` and `build_result` are kept as **a pair, from one side**. If only one side has a `build_result`, take that side's pair. If both do, take the pair whose `build_result.ran_at` is later (local on a tie). If neither does, take local's `recipe` when local has one, else remote's. A key that is absent stays absent; never write `null`.
3. `stats` holds at least: `local_only`, `remote_only`, `shared`, `total`, `first_seen_kept_earlier` (count of shared keys whose `first_seen` differed), `periods_unioned` (count of shared keys whose period *sets* differed), `remote_newer` (count of shared keys where remote won).

Worked examples (shaped like real rows):

| local | remote | merged |
|---|---|---|
| `first_seen 12-20T13:00`, `last_seen 12-22T13:00`, `stars 120`, `periods [daily]`, `recipe R` | `first_seen 12-19T07:22`, `last_seen 12-22T07:22`, `stars 125`, `periods [daily, weekly]` | `first_seen 12-19T07:22`, `last_seen 12-22T13:00`, `stars 120` (local is newer, even though it has fewer stars), `periods [daily, weekly]`, `recipe R` |
| `last_seen 12-21T13:00`, `stars 40`, `description "old"` | `last_seen 12-22T07:22`, `stars 38`, `description "new"`, `foo 1` | `last_seen 12-22T07:22`, `stars 38`, `description "new"`, `foo 1` |
| `recipe A`, `build_result {ran_at 12-20}` | `recipe B`, `build_result {ran_at 12-21}` | `recipe B`, `build_result {ran_at 12-21}` (the pair stays together) |
| equal `last_seen`, `stars 10` | equal `last_seen`, `stars 11` | `stars 10` (a tie goes to local, so running again changes nothing) |

### Sync flow (Feature 2)

All git calls are `subprocess.run([...], cwd=HERE, capture_output=True, text=True, encoding="utf-8")` with list arguments and no shell. Never use `git stash`, `reset`, `rebase`, `--force`, or `checkout` on any path other than `registry.json`.

1. **Git mode** applies only if `git rev-parse --show-toplevel` succeeds and resolves to the same path as `HERE`, and `--from`/`--no-pull` were not given. Otherwise use **merge-only mode** and say why in the report: `not a git checkout root`, `--no-pull` or `--from`.
2. Git mode: `git fetch origin main`. If the fetch fails, print git's stderr, fall back to the remote side already at `origin/main`, and if that doesn't exist either, exit non-zero without writing anything.
3. Remote side: `git show origin/main:registry.json`, or the `--from FILE` contents. A non-zero exit or a missing file means the remote side is `{}`, plus a warning.
4. Local side: `load()`. A missing file means `{}`. **Invalid JSON on either side: exit non-zero and write nothing.**
5. `merged, stats = merge_registries(local, remote)`.
6. `--dry-run`: print the report and stop. Nothing is written, and HEAD, the index and the working tree stay exactly as they were.
7. Write `merged` to `HERE/registry.json.sync-backup` **before** touching git, so a crash between steps can't lose data. Remove the backup only after step 9 succeeds.
8. Git mode, and only when `git rev-parse --abbrev-ref HEAD` is `main` and `git rev-list --count main..origin/main` > 0: run `git checkout -- registry.json` (only if that file is dirty), then `git merge --ff-only origin/main`. Record success, or git's first error line.
9. **Always** `save(merged)`, whether the fast-forward succeeded or failed, and also when it was skipped because HEAD wasn't `main` or `main` was already current.
10. Exit 0 if the registry was written, even when the fast-forward failed (the report says why). Exit non-zero only in the "write nothing" cases above.

### Report (Feature 3)

At most about 8 lines. It must contain these numbers and words, so tests can grep for them:
`local-only <n>`, `remote-only <n>`, `first_seen kept earlier <n>`, `periods unioned <n>`, `registry <total> repos`, and one `main:` line that reads `fast-forwarded <k> commits`, `already up to date`, `not on main (<branch>)`, `fast-forward failed: <git first line>`, or `skipped (<reason>)`. With `--dry-run` the first line is `dry run: nothing written`.

### Push (Feature 5)

`--push` works in git mode only, and only after a successful step 9 with HEAD on `main`. If `git diff --quiet -- registry.json` says the file is unchanged, report `push: nothing to commit`. Otherwise: `git add registry.json`, `git commit -m "factory: sync registry"` (commit nothing else, even if other files are staged: use `git commit -m ... -- registry.json`), then `git push origin main`. If the push is rejected, fetch, re-merge and fast-forward once (steps 2 to 9, which now includes the local commit; if `main` has diverged, report it and stop), commit again if needed, and push once more. If the push still fails, print `push: rejected, run sync again later` and exit 0. Never use `--force`.

## Acceptance criteria

Run everything from the worktree root. A criterion that mentions a "temp repo" is built inside the test with `tempfile` + `git init --bare` + `git clone`, all local, with no network.

1. `python -m unittest discover -s tests` passes, and every test that existed before passes without changes (no existing test file is edited except to add imports, and ideally not even that).
2. `python factory.py --help` lists `sync`, and `python factory.py sync --help` shows `--dry-run`, `--no-pull`, `--from` and `--push`. `git diff main -- factory/cli.py factory/daemon.py` is empty.
3. Unit tests in `tests/test_sync.py` reproduce each row of the worked-examples table exactly: newer side wins the snapshot even with fewer stars, the unknown field is kept, the recipe/build_result pair stays together, and a tie goes to local.
4. Unit test: a key on only one side, in both directions, ends up in `merged`, and `stats.local_only`/`remote_only` count them.
5. Unit test: `first_seen` is the minimum and `last_seen` the maximum, including when the two timestamps differ only in the seconds. `periods` merges `['daily']` with `['weekly', 'daily']` into `['daily', 'weekly']`.
6. Unit test: `recipe` exists only on local and remote is newer, and the merged entry still has local's `recipe`. Neither side has `recipe`, and the merged entry has no `recipe` key (not `None`).
7. Unit test (properties) on a fixture of at least 6 keys covering the cases above: `merge(merge(L, R)[0], R)[0] == merge(L, R)[0]` (idempotent), `set(merge(L, R)[0]) == set(merge(R, L)[0])`, and neither input is changed (compare against a `copy.deepcopy` taken before the call).
8. Unit test: `save(merged)` and then `load()` gives back an equal dict, and the file ends with `"\n"`, has keys sorted and uses indent 2.
9. `--from` test, with `REGISTRY` patched to a temp dir: `sync --from other.json` writes the union, prints `remote-only <n>` and `registry <total> repos`, and the `main:` line says `skipped (--from)`. Running it a second time leaves the file byte-for-byte the same.
10. `--dry-run` test: the report starts with `dry run: nothing written`, and the registry file's bytes and mtime are unchanged.
11. Invalid JSON in `--from` or in the local file: the command exits non-zero, and the local file's bytes are unchanged.
12. **Git test, the main scenario (temp repo):** a bare origin; a "ci" clone that commits a `registry.json` adding key `b` and a `weekly` period on shared key `a`; a "pc" clone at the older commit with a dirty `registry.json` adding key `c`. Running sync in "pc" (with `HERE`/`REGISTRY` patched to it) gives: `git rev-list --left-right --count main...origin/main` → `0\t0`, the report says `fast-forwarded 1 commits`, `registry.json` contains `a`, `b` and `c`, `a.periods` contains both periods, and no `registry.json.sync-backup` is left behind.
13. Git test: the same setup plus a dirty `other.txt` that the incoming commit also changes. The fast-forward fails, the report shows `fast-forward failed:`, `main` is still behind, `other.txt` still has the local edit, and `registry.json` still holds the merged union. The command exits 0.
14. Git test: HEAD in "pc" is a branch other than `main`. Nothing is fast-forwarded, the report says `not on main (<branch>)`, and `registry.json` holds the union.
15. Git test: `--push` with a local bare origin. Afterwards `git -C ci pull` shows `registry.json` with key `c`, the new commit's message is `factory: sync registry`, and it changes only `registry.json`. A second `--push` prints `push: nothing to commit`.
16. Merge-only fallback: with `HERE` a plain temp dir (not a git repo) and no flags, sync runs, the `main:` line says `skipped (not a git checkout root)`, and it exits 0.
17. A real-data smoke test, done by hand by the tester (not in the suite): copy `D:\factory\registry.json` and `git -C D:\factory show origin/main:registry.json` into a temp dir, then run `FACTORY_HOME=<tmp> python factory.py sync --from <tmp>/remote.json --dry-run`. `registry <n> repos` equals `len(set(local) | set(remote))` computed with a one-line Python check (it was 640 on 2026-12-22), and `D:\factory` is not touched (`git -C D:\factory status --short` is the same before and after).
18. Worktree hygiene: `git status --short -- factory tests skills scripts` is empty after committing, or every path it lists is in `git diff --name-only main...HEAD`.

## Builder task list

1. In `factory/scanner.py`: add `encoding="utf-8"` to `load()`/`save()`, then add `merge_registries()` (pure) and its helpers next to `merge()`.
2. Add `_git(*args)` (a thin `subprocess.run` wrapper, cwd=`HERE`, returning `(rc, stdout, stderr)`), plus `cmd_sync(a)`, which implements the flow exactly as numbered above, and `_sync_report(stats, main_line, dry)`.
3. Register `sync` in `register()` with `--dry-run`, `--no-pull`, `--from` (dest `from_file`) and `--push`, and add a line to the module docstring. Don't touch `cli.py`.
4. Write `tests/test_sync.py`: unit tests for criteria 3 to 8, CLI tests for 9 to 11 and 16 (patch `scanner.HERE` and `scanner.REGISTRY`), and git tests for 12 to 15 using local bare repos. Set `user.name`/`user.email` per clone and set `GIT_CEILING_DIRECTORIES`, so the temp repos never find the factory repo above them.
5. Run the full suite, then the hand smoke test in criterion 17, and paste its report into `projects/internal/add-factory-sync-merge/README.md`.
6. Commit `factory/scanner.py`, `tests/test_sync.py` and the project README. Check criterion 18.

## Out of scope (reviewer: don't ask for these)

- **Calling sync from `daemon.scout_job` before each scan.** `daemon.py` has uncommitted edits on `main`. It's a one-line follow-up once those are committed; file it as a new idea.
- A git merge driver (`.gitattributes` `merge=factory-registry`) and changes to the CI workflow.
- Making CI and the daemon scan the same periods and limits.
- The `html_url` vs `url` mismatch in `daemon.py:423` (filed separately).
- Merging `CATALOG.md` (CI regenerates it from the registry), or any other file.
- Resolving a diverged `main` (local commits plus remote commits). Sync reports it and leaves it alone.
- Running sync against the real `D:\factory` checkout as part of the build. The operator does that after the merge.
