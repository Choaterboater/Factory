# Tests for the hunt layer's safety guards

Idea #34 / task 218 / build 23. This is a change to the factory itself, so the code lives at the **worktree
root**, not in this folder. This folder holds only SPEC.md, RESEARCH.md, TESTS.md, REVIEW.md and this README.

> **Before this PR merges, read "For the shipper" below.** On 2026-12-21 every code file listed here was still
> untracked or modified (not committed) in the worktree. `pipeline.py` calls `github.ship(..., paths=[self.rel, …])`,
> which runs `git add -A projects/internal/tests-hunt-layer-s` only. An automatic ship therefore commits these
> notes and **none of the code or tests**.

What it does: it adds `unittest` coverage for every guard between a hunt agent and a live bug-bounty program
(scope sync, the never-submit scan, scrubbing, finding status and payouts, and the `huntreq.mjs` allowlist). It
also fixes the bugs those tests found (B1-B6, B10, B13) and records the rest as expected failures.

| File (worktree root) | What |
|---|---|
| `tests/test_hunt.py` | **new**: 51 `unittest` tests for every guard between an agent and a live program |
| `tests/__init__.py` | **new**: puts `tests/` on `sys.path`, so `python -m unittest tests.test_hunt` can `import _home` |
| `factory/hunt.py` | imported verbatim from `D:\factory`, then fixes B1, B2, B3, B4, B5 (`SubmitFound`), B6, B10 |
| `factory/pipeline.py` | the 33-line hunt diff from `D:\factory` (verbatim), then B5: `SubmitFound` → `PipelineError` |
| `factory/db.py` | the one `from . import hunt as _hunt` line from `D:\factory` (verbatim) |
| `tests/test_hunt_acceptance.py` | **new** (Sentinel, QA): 17 tests that re-derive each SPEC acceptance criterion, plus extra B13 redirect probes and the S1 expected failure |
| `tests/test_templates.py` | the one-line `EXPECTED_KINDS` hunt addition from `D:\factory` (verbatim; without it the suite fails once the templates exist) |
| `templates/hunt-*/` | imported verbatim; then B13 in `tools/huntreq.mjs`, identical in all five copies |

## Install, run, test

No install step: Python 3.14 stdlib only. Node (any version with `fetch`, 18+) runs the huntreq tests. Without
node, those two TestCases are skipped. Run everything from the worktree root
(`D:\factory\worktrees\internal-tests-hunt-layer-s`):

```
python -m unittest tests.test_hunt -v            # 51 tests, OK (expected failures=8), 6.3 s
python -m unittest tests.test_hunt_acceptance    # 17 tests, OK (expected failures=1), 5.3 s
python -m unittest discover -s tests             # 220 tests, OK (skipped=1, expected failures=9), 37 s
md5sum templates/hunt-*/tools/huntreq.mjs        # one hash for all five: 12db8ca7f45cc055f5b37152d97dea95
```

Herald re-ran all four on 2026-12-21 with Python 3.14.0 and Node v26.13.1, and the results are above. The
builder's draft said "203 tests, expected failures=8". That was before Sentinel added `test_hunt_acceptance.py`
(+17 tests, +1 expected failure, S1). The full suite is 152 baseline + 51 + 17. The one skip is the existing
`test_templates.test_no_enclosing_repo_is_standalone`, not one of the new tests. The md5s are of the CRLF
working-tree files. Git stores them as LF (`core.autocrlf=input`), like the original.

The tests never touch the real world. Each one gets a temp DB (`db.connect(tmp/"t.db")`) and patches
`hunt._recon_dir`, `hunt.fetch_scope` and `hunt.ocr_image`. The only sockets are `http.server`s the tests
start themselves on `127.0.0.1:0`.

## What is covered

- **F1 regressions** (pass on the unfixed module too): `ScopeSyncTests`, `NeverSubmitTests` (every `BANNED`
  needle, plus all five templates passing their own guard), `ScrubTests`, `StatusAndPayoutTests`, and
  `HuntreqTests` (off-list host gives exit 3; a ban beats a wildcard; missing, invalid or empty scope gives exit 2).
- **F2 fixes**:
  - B1: a finding with no `verification:` line becomes a `lead`.
  - B2: `_cents` is exact, never raises, and is fuzzed with 3000 random strings.
  - B3: reconcile deletes only `lead`/`confirmed` rows with no payout, and never deletes when nothing parses.
  - B4: `project=""` raises before anything is deleted.
  - B5: `hunt.SubmitFound` is a new `HuntError` subclass.
  - B6: root files, `.ts`/`.cjs`/`.mts`/`.cts`, and any letter case are now scanned.
  - B10: Bearer/Basic tokens, Cookie and Set-Cookie headers, HAR header values and cookie lists, any drive or
    case of `X:\Users\name` with the separator kept (so JSON stays valid), `/Users/name`, `/home/Name`, and
    `deviceid` in any case are redacted. API paths like `/users/42` are left alone. `.har .html .htm .csv
    .yaml .yml .py` are now scrubbed.
  - B13: `huntreq.mjs` follows redirects by hand. It re-checks the allowlist and bans on every hop and allows
    at most 5 hops. A refused hop is logged to `requests.log`, and the request is never sent. 303 responses,
    and 301/302 after a POST, become a body-less GET. Session `Authorization`/`Cookie` headers are dropped
    when a hop changes origin.
- **F3 pipeline wiring** (`PipelineHuntWiringTests`): this is the **full version**. It drives the real
  `pipeline.run_job` for a `hunt-web-api` goal with `FakeEngine`, a fake git and `github.ship` mocked. When
  the builder writes `tools/send.mjs` with `api.hackerone.com`, `run_job` raises `PipelineError`, `ship` is
  never called, and the build ends as `error` with no PR. A clean hunt reaches `ship` and indexes its findings.
- **F4 random walk** (`FindingsLifecycleTests`, seed 34218, 300 steps, projA and projB): it checks three
  invariants after every step. Drafted, submitted or paid rows never disappear. No payout is orphaned. Indexing
  one project never changes the other. **AC 15 checked:** with the B3 fix reverted locally, the walk fails with
  `protected finding(s) [1, 2] disappeared` and prints `seed=34218` plus the step list. The fix was restored
  afterwards.
- **F5 known gaps**: 8 `expectedFailure` tests (B7a-d, B8, B9, B11, B12), each with a `# B<n>:` comment.

Also checked: with the old `huntreq.mjs` put back, the B13 test fails. The old script followed the 302 and
printed the off-scope server's body.

## What testing and review found

**TESTS.md** (Sentinel): AC 1-17 PASS. AC 18 (clean `git status`) and AC 19 (commit split) were SKIPPED because
both are commit steps; see below. Mutation checks: the old `huntreq.mjs` fails 7 redirect subtests plus the
builder's B13 tests, and 32 of the builder's fix tests fail or error on the original `hunt.py`.

**REVIEW.md** (Sentinel): no blocking problems. B1-B5, B10 and B13 were checked in the code, not just in the
tests.

Found, but **not fixed** in this change (fails closed, so it can't leak, but it can block a ship):
- **S1:** since B6 the root scan reads the factory-written `scope.json`. If a program's scope `instruction` text
  contains a `BANNED` needle (for example `hackerone.com/reports/123`), it raises `SubmitFound`, and since B5
  the build ends with no PR. None of the 8 programs in `D:/hackerone/recon/programs` trips this today. Fix:
  skip factory-written root files in `assert_no_submit`, then remove the `expectedFailure` on `test_s1_…`.
- Matching ignores case, so an in-scope app's own `createReport`/`submitReport` API name in a repro script
  blocks ship.
- The B10 `Authorization` pattern also redacts the next word in prose (cosmetic). `scrub` now rewrites `.py`
  repro scripts in place, so a repro that needs a real `/home/<user>` path would behave differently.

## For the shipper (read before committing)

0. **The factory's own `ship()` is not enough here.** It runs `git add -A projects/internal/tests-hunt-layer-s`
   (plus a workflow file, if one exists), so the files at the root stay uncommitted. Someone has to commit
   `factory/hunt.py factory/db.py factory/pipeline.py tests/__init__.py tests/test_hunt.py
   tests/test_hunt_acceptance.py tests/test_templates.py templates/hunt-*/` on this branch before or instead of
   the automatic ship. Herald was told not to commit, so this was not done.
   The `ship` config uses `merge_method: squash`, which collapses the two commits in step 1 into one on
   `main`. If AC 19's split must survive on `main`, merge this PR with a merge commit instead.

1. **Commit split (SPEC AC 19).** The verbatim import has to be its own first commit, with the fixes in a
   second one. The originals are still in `D:\factory`'s working tree, so the shipper can do it like this:
   - Copy `D:\factory\factory\hunt.py` and `D:\factory\templates\hunt-*\` over the worktree files. Apply
     `git -C D:/factory diff factory/db.py factory/pipeline.py tests/test_templates.py` to a clean checkout of
     those three files. Commit that as "import uncommitted hunt layer from main working tree (verbatim)".
   - Then restore this build's versions and commit the fixes and tests, **including
     `tests/test_hunt_acceptance.py`**.

   `sha256(D:\factory\factory\hunt.py)` = `35dcd9dad84f…4c48dbda`. Herald re-checked it on 2026-12-21 and it
   is unchanged. This build's fixed `factory/hunt.py` is `4b841e6e…df683488`.
2. `ship()` only stages `projects/…`. Run `git add` for `factory/ tests/ templates/hunt-*` explicitly. Then run
   `git status --short -- factory tests templates scripts skills`, which must come back empty
   (worktree-dirty-before-ship), and `git diff --name-only origin/main...HEAD`, which must list
   `tests/test_hunt.py` and `tests/test_hunt_acceptance.py`.
3. Put this warning in the PR body: "`main` has these files uncommitted. Commit or discard them in
   `D:\factory` before merging, or the merge will refuse to overwrite untracked files."
4. PR body lists: fixed B1-B6, B10, B13. Left as expected failures: B7a-d, B8, B9, B11, B12, and S1 (Sentinel). F3 is the full
   `run_job` version. AC 15 result is as above.

## Later (not in this change)

- S1 and the other items under "What testing and review found".

- `upsert_finding` matches on `(customer, title)` only. Two projects of the same customer that use the same
  title share one row, and indexing one project moves the row to it. The F4 walk uses titles unique to each
  project, so it doesn't hit this. The fix is to match on `project` too, and the web and CLI callers need
  checking first.
