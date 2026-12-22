PASS

# REVIEW: `factory sync` (Sentinel, 2026-12-22)

Reviewed the uncommitted diff in `factory/scanner.py` (+338/-3), `tests/test_sync.py` (builder) and
`tests/test_sync_acceptance.py` (tester) against SPEC.md.

## Ship checklist (do this first, AC 18)

Nothing is committed on `factory/internal-add-factory-sync-merge` yet (`git log main..HEAD` is empty). Commit:
`factory/scanner.py`, `tests/test_sync.py`, `tests/test_sync_acceptance.py`, `projects/internal/add-factory-sync-merge/`.
Then `git status --short -- factory tests skills scripts` must be empty, or every path it lists must be in
`git diff --name-only main...HEAD`. `git diff main -- factory/cli.py factory/daemon.py` is empty (checked).

## What I checked

- `python -m unittest tests.test_sync tests.test_sync_acceptance` (with `PYTHONIOENCODING` unset): **47 tests, OK**.
  TESTS.md reports the full suite at 199 OK.
- Merge rules, read line by line against the spec's order: newer-by-`last_seen` overlay with local winning ties
  and missing values; `first_seen` min and `last_seen` max compared as datetimes (naive counted as UTC); `periods` in
  local order with remote additions appended; the `recipe`/`build_result` pair taken from one side and never
  written as `null`; inputs deep-copied. Idempotence holds because `merged.last_seen == remote.last_seen` is a tie, which
  goes to local.
- Sync flow: the backup is written before any git call and removed only after `save()`. `save(merged)` always runs after
  the fast-forward attempt, whether it worked or not. No stash, reset, rebase or force anywhere. `checkout` only
  touches `registry.json`. Invalid JSON on either side (including a non-object or undecodable file) gives exit 2
  with nothing written. A failed fetch with no `origin/main` gives exit 2.
- `--push`: the builder's test simulates a rejection (CI pushes between fetch and push) and checks that the
  retry lands all four keys. The tester's test checks that a separately staged file isn't committed.
- My own hand test of the real PC setup: `core.autocrlf=input` with a **CRLF** dirty local registry (that's how
  `D:\factory\registry.json` is on disk today), `main` 1 behind, then `sync --push`. The fast-forward worked, the pushed
  blob is LF (0 `\r`), it holds the union, the remote has no CRLF churn, and `git diff --quiet` is clean afterwards.

## Later (does not fail the review)

1. `factory/scanner.py` `save()`: `Path.write_text` translates `\n` into `\r\n` on Windows. This was already there
   before this change. Because of it, `git status` still lists `registry.json` as ` M` after a successful sync and
   push, even though the content is identical (`git diff --quiet` → 0). Fix: `open(REGISTRY, "w", encoding="utf-8",
   newline="\n")`. That would also stop the daemon writing CRLF.
2. `--dry-run` in git mode still runs `git fetch origin main`, which moves `refs/remotes/origin/main`. HEAD, the index and the
   working tree stay put, as the spec requires. It's documented in the README. Consider skipping the fetch on `--dry-run`, or
   adding a note to the report.
3. `--push` builds its commit with plumbing (`hash-object`, a temporary index, `commit-tree`, then a fast-forward after
   the push succeeds) instead of `git commit -m ... -- registry.json`. The observable behaviour meets AC 15, and it's safer
   because `main` moves only after the push. This is an intended deviation and is documented.
4. After a push retry, the printed counters and the `main:` line come from the first sync pass, not the retry.
   They're only informational.
5. `_fast_forward` uses `git checkout HEAD -- registry.json` where the spec has `git checkout -- registry.json`. A *staged*
   registry change is unstaged as well. No data is lost, because the merged content is in the backup and gets saved
   afterwards.
6. The `first_seen kept earlier` and `periods unioned` counters compare against the raw remote, so a second sync
   still shows non-zero counts while the file stays byte-identical. Showing "changed vs. local" counts would make
   them less confusing.
7. Follow-up idea (out of scope here): call `sync --no-pull`/`sync` from `daemon.scout_job` once `daemon.py`'s local
   edits are committed.
