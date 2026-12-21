PASS

# TESTS: tests for the hunt layer's safety guards (idea #34 / task 218 / build 23)

Sentinel, 2026-12-21. Everything was run from the worktree root `D:\factory\worktrees\internal-tests-hunt-layer-s`
with Python 3.14 and Node on PATH, so the node tests ran and were not skipped. `PYTHONIOENCODING=utf-8` was set
in the shell, but nothing here depends on it.

GATES.md says "no install/build/test commands found; gates skipped". It is a stdlib Python change with no
build step, so "the build" here means the test suites below.

## My tests

I added `tests/test_hunt_acceptance.py`: 17 tests, written separately from the builder's fixtures. Each one
re-derives an acceptance criterion from SPEC.md's wording. It also probes B13 with redirect shapes the
builder's test doesn't use: a protocol-relative `Location`, an uppercase scheme and host, a 307 POST with a body,
a two-hop chain, a redirect to a banned host, and a `file:` redirect. **The shipper must commit this file too**
(AC 18).

Mutation checks, run on a throwaway copy of the code with the originals from `D:\factory` put back:
- My redirect probes fail on the old `huntreq.mjs`, with 7 failing subtests (the old script followed every redirect).
- The builder's B13 tests fail on the old `huntreq.mjs`.
- On the original `hunt.py`, 32 of the builder's fix tests fail or error. So the fix tests really depend on the fixes.

## Results

```
python -m unittest tests.test_hunt -v           Ran 51 tests in 6.4s   OK (expected failures=8)
python -m unittest tests.test_hunt_acceptance   Ran 17 tests in 5.3s   OK (expected failures=1)
python -m unittest discover -s tests            Ran 220 tests in 37s   OK (skipped=1, expected failures=9)
```
The one skip is the existing `test_templates.test_no_enclosing_repo_is_standalone`, which is in the baseline.
Full suite = 152 baseline + 51 + 17. The 9th expected failure is my S1, described below.

| # | Criterion | Result | How it was checked |
|---|---|---|---|
| 1 | `test_hunt.py`: `import _home` first; only stdlib and `factory` imports | PASS | grep, plus an `ast` check (`test_ac1_…`) |
| 2 | `tests.test_hunt` exits 0 with `expected failures=8` and no unexpected successes | PASS | output above |
| 3 | The 8 expected failures are exactly F5's, each with a `# B<n>` comment directly above | PASS | grep; `test_ac3_…` checks all of b7a-d, b8, b9, b11 and b12 |
| 4 | The full suite exits 0 with ≥ 152 + new tests run, and no new skips | PASS | 220 run (152 + 51 + my 17); skipped=1 is the baseline skip; the node tests ran |
| 5 | No real-world paths in the test module; recon dir, fetch and OCR always patched | PASS | grep finds nothing (`test_ac5_…`); `HuntCase.setUp` patches all three for every hunt TestCase |
| 6 | B1: no `verification:` line gives one `lead` row with `verified=0` | PASS | builder's test + `test_ac6_…` |
| 7 | B2: the five `_cents` values are exact | PASS | builder's test + `test_ac7_…` (also junk inputs, which never raise) |
| 8 | B3: a renamed submitted finding and its payout survive; an empty file deletes nothing | PASS | builder's test + `test_ac8_…` |
| 9 | B4: `project=""` raises `HuntError`; projB's confirmed row stays | PASS | builder's test + `test_ac9_…` |
| 10 | B5: `tools/send.mjs` with `api.hackerone.com` means `github.ship` is not called; `SubmitFound` is a subclass of `HuntError` | PASS | `PipelineHuntWiringTests` (the full `run_job` version) + `test_ac10_…` |
| 11 | B6: table rows (root `submit.py`, `.ts`, `.cjs`, uppercase host) each raise | PASS | builder's test + `test_ac11_…` (`.mts` too) |
| 12 | B10: every pattern is redacted; a `.har` file is rewritten | PASS | builder's test + `test_ac12_…` (my own fixtures) |
| 13 | B13: an off-scope 302 gives exit 3 and `REFUSED`, and server B logs 0 requests; a same-host 302 is followed with exit 0 | PASS | builder's test + `RedirectProbes` (4 more redirect shapes, a banned hop, a `file:` hop) |
| 14 | One md5 for all five `huntreq.mjs` copies; the B13 test uses the `hunt-web-api` copy | PASS | all five are `12db8ca7…`; `HUNTREQ` points at `hunt-web-api` |
| 15 | The F4 walk is seeded and passes; reverting B3 makes it fail with the seed printed | PASS | I reverted B3 on a throwaway copy: `protected finding(s) [1, 2] disappeared … seed=34218, steps so far:` |
| 16 | The F1 regression tests pass on the unfixed code | PASS | original `hunt.py` and `huntreq.mjs` from `D:\factory`: the 5 F1 classes ran 19 tests, OK |
| 17 | `tests.test_hunt` finishes in under 30 s | PASS | 6.4 s (6.7 s wall clock) |
| 18 | Ship hygiene: `git status --short -- factory tests templates scripts skills` is empty after the final commit | SKIPPED | Nothing is committed yet; the commit is the shipper's step. Right now it lists the hunt layer, `tests/__init__.py`, `tests/test_hunt.py` and `tests/test_hunt_acceptance.py`. The shipper must re-run it after committing. |
| 19 | The verbatim import is the first commit; its `hunt.py` sha256 matches `D:\factory` | SKIPPED | No commits on the branch yet (shipper's step). `D:\factory\factory\hunt.py` is still `35dcd9da…4c48dbda`, matching the README. |

## Found while testing (not in SPEC; the next step should look at it)

**S1: B6 plus B5 now block ship for any program whose scope text mentions a banned string.** B6 makes
`assert_no_submit` scan the project root, and `.json` is in `SUBMIT_SCAN_SUFFIXES`. So it now scans
the `scope.json` that `sync_hunt_scope` writes into the same `projdir`. That file includes each target's
`instruction`, which is free text from the program. Text like "Duplicates of hackerone.com/reports/12345 are
not eligible" or "do not hit /reports.json" raises `SubmitFound`, and since B5 that ends the build with no PR.
The original code only scanned `tools/`, `repro/` and `scripts/`, so this is new with this change. It fails
closed (no leak), but a whole program becomes unshippable. Repro (now in the suite as an expected failure,
`test_s1_…`):

```
factory.hunt.SubmitFound: the factory prepares reports, it does not submit them. Found:
  scope.json: hackerone.com/reports
```
Suggested fix: skip the factory-written `scope.json` (and other factory-written files) in the root scan, then
remove the `expectedFailure` decorator.

## Later (not failures)

- Matching without regard to case makes `createreport` and `submitreport` match an in-scope app's own API name
  (`/api/createReport`) in a repro script. That also fails closed and blocks ship.
- All five `huntreq.mjs` copies went from LF to CRLF line endings (the original is LF). With `core.autocrlf=input`
  git stores LF, so the committed bytes stay the same everywhere, but the local md5s (`12db8ca7…`) are of the CRLF
  files.
- The builder's README notes that `upsert_finding` matches on `(customer, title)` only, so two projects that use
  the same title share one row. I didn't probe this further; it's outside this SPEC.
