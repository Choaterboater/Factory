# SPEC: tests for the hunt layer's safety guards

Job: idea #34 / task 218 / build 23. Owner of this spec: Atlas. Builder: whoever picks up the build step.
The idea text in `factory.db` stops after "They would cover:", so the list of guards below comes from
RESEARCH.md §2 (a probe of the live module) plus Atlas's own re-check on 2026-12-21. Atlas re-ran the
worst finding: with a local 302 from `127.0.0.1` to `localhost`, `huntreq.mjs` returned exit 0 and the
off-scope server **received `/leak`** (B13 is real, not just something read in the code).

## Read this first: where the code goes and the blocker

This is a change to the factory itself, not a project. **There is no scaffold and no `.factory/project.json`.**
The project folder only holds this SPEC and RESEARCH.md. Every code change goes under the **worktree root**:

| Target file (repo root of this worktree) | What changes |
|---|---|
| `tests/test_hunt.py` | **new**: the test module (the main deliverable) |
| `factory/hunt.py` | small fixes: B1, B2, B3, B4, B6, B10 (see Feature 2) |
| `factory/pipeline.py` | B5 only: a never-submit hit stops `ship()` |
| `templates/hunt-*/tools/huntreq.mjs` (all 5) | B13: re-check every redirect hop |
| `factory/db.py` | only the one `from . import hunt as _hunt` line, if it gets carried (Task 1) |

Do not touch `factory/cli.py`, `daemon.py`, `web/`, `registry.json` or `agents/`. Those have unrelated
uncommitted work on `main`.

**Blocker (checked 2026-12-21 with `git -C D:\factory status --short`).** The whole hunt layer is uncommitted
on `main`. Build worktrees start from committed `main` (`883e206`/`5dad7fb`), so none of it is here:
- `?? factory/hunt.py` (661 lines, migrations 300 and 301)
- ` M factory/db.py`: one line, `from . import hunt as _hunt`, which registers the migrations
- ` M factory/pipeline.py`: 33 lines, all of them hunt: the `hunt` import, 4 `KIND_HINTS` rows, the
  `sync_hunt_scope()` call, and the `sync_hunt_scope`/`index_hunt_findings` methods
- `?? templates/hunt-{web-api,mobile-android,desktop-dotnet,firmware,source-oss}/` (about 40 KB each; all
  five `tools/huntreq.mjs` copies are byte-identical, md5 `169333f8…`)

**Do not recreate any of this from memory.** Task 1 gives the order to follow.

## What it does and who it is for

`tests/test_hunt.py` is a stdlib `unittest` module that pins down every automated guard between a factory
agent and a live bug-bounty program: scope sync, the `huntreq.mjs` host allowlist, the never-submit guard,
evidence scrubbing, and the findings and payout bookkeeping. It is for the owner, who hunts through the
`hunt-*` templates and would lose their HackerOne account over one off-scope request or one scripted
submission (RESEARCH §1), and for Sentinel and Atlas, who need a red test before any program is hunted for
real. The tests assert **intended** behaviour. Bugs that cause off-machine leaks, crashes or data loss
are fixed in this same change. The remaining design gaps are written as `@unittest.expectedFailure` tests,
so they show up in every run until someone fixes them.

## Language, framework, how it runs

- Python 3.14 (this PC), stdlib only: `unittest`, `unittest.mock`, `tempfile`, `subprocess`, `http.server`,
  `random`. **No new dependencies.** No pytest fixtures and no Hypothesis (RESEARCH §3).
- The module starts with `import _home` before any `factory` import, like every other test module.
- Each TestCase uses a fresh temp dir and `db.connect(tmp/"t.db")`.
- Always patch `hunt._recon_dir`, `hunt.fetch_scope` and `hunt.ocr_image`. Never touch `D:/hackerone`, the
  network beyond `127.0.0.1`, or the real `D:\factory\factory.db`.
- Node tests run `node <tmp>/tools/huntreq.mjs …` as a subprocess. Node v26 is installed here. Guard them
  with `@unittest.skipUnless(shutil.which("node"), "node not installed")`.
- Run: `python -m unittest tests.test_hunt -v` and the full suite `python -m unittest discover -s tests`,
  both from the worktree root. Baseline before this change: **152 tests, OK (skipped=1)**.

## Features

### F1. Regression tests for the guards that already work (RESEARCH §2, last paragraph)
These must pass now and keep passing.
- `ScopeSyncTests`: `sync_scope(fetch=False)` with no local scope raises `HuntError`. A fetch that
  produces nothing raises `HuntError`. A scope with no bounty-eligible entries raises `HuntError`.
- `NeverSubmitTests`: `tools/x.mjs` containing `api.hackerone.com` raises `HuntError`. The same applies to
  each other `BANNED` needle (table-driven).
- `ScrubTests`: `C:\Users\alice\…` becomes `C:\Users\<owner>`, a UUID becomes `<uuid>`, and a gmail
  address is redacted.
- `StatusAndPayoutTests`: `set_status(…, "bogus")` raises. `record_payout` raises for a missing finding,
  a zero amount and an unknown status. `set_payout_status` raises for an unknown status and a missing payout.
- `HuntreqTests` (node): an off-list host gives exit 3 and `REFUSED`. A host matched by `*.x.test` in
  scope but listed in `bans.txt` gives exit 3 with "banned" (a ban beats a wildcard). A missing
  `scope.json`, invalid JSON, empty `allowed_hosts` and empty `targets` each give exit 2.

### F2. Fix the crash, data-loss and leak bugs, with tests that prove each fix (RESEARCH §2, §4.3)
Each test's name or docstring names its bug (`B1`…).
- **B1** `upsert_finding`: a finding with no `verification:` line is stored with `verified = 0` and
  status `lead`. No `IndexError`.
- **B2** `_cents`: never raises on any string. `"1,000.50"` → `100050`, `"$1.5"` → `150`,
  `"$1.5k"` → `150000`, `"0 (likely known: #23520)"` → `0` (first number only, as now), `""` → `None`.
- **B3** `scrub_and_index` reconcile: it deletes only rows whose status is `lead` or `confirmed` **and**
  that have no `hunt_payouts` row. If FINDINGS.md parses to zero findings (missing, empty or garbled),
  it deletes nothing.
- **B4** `scrub_and_index` with `project=""` raises `HuntError` before it deletes anything. The `LIMIT 1`
  fallback is removed.
- **B5** never-submit must block ship: `assert_no_submit` raises `hunt.SubmitFound`, a new subclass of
  `HuntError`. `Job.index_hunt_findings` turns `SubmitFound` into `PipelineError`, so `ship()` is never
  reached. Any other `HuntError` stays a warning, as now.
- **B6** `assert_no_submit` also scans files at the project root (non-recursive) and `.ts`, `.cjs`
  and `.mts` files, and it matches without regard to case (`API.HackerOne.com`). String concatenation is
  out of scope.
- **B10** `scrub_text` / `scrub` also redact:
  - `Authorization: Bearer <tok>` → `Authorization: Bearer <redacted>`
  - `Cookie:` and `Set-Cookie:` header values → `<redacted>`
  - `[A-Za-z]:\Users\<name>` in any case and on any drive. The username must be gone and `<owner>` present.
  - `/Users/<name>` → `/Users/<owner>`, and `/home/Alice` (uppercase) → `/home/<owner>`
  - `deviceid=` in any case

  `scrub` also processes `.har`, `.html`, `.csv`, `.yaml`, `.yml` and `.py`.
- **B13** `huntreq.mjs`: `fetch` uses `redirect: 'manual'`. On a 3xx with a `Location`, it resolves the
  URL, runs `allowed()` on the new host, and follows only if allowed, up to 5 hops. An off-scope hop
  prints `REFUSED: <host> …` and exits 3 **without sending the request**. The same edit goes into all
  five template copies, and they stay byte-identical.

### F3. Pipeline wiring test (RESEARCH §4.4)
A test drives the real `Job` code, not only `hunt` functions. A hunt-kind job whose project has
`tools/send.mjs` containing `api.hackerone.com` must not ship: `github.ship` (mocked) is never called,
and the build ends in a non-pass status. Model it on `tests/test_pipeline.py`'s `PipelineTest`
(`FakeEngine`, `FakeGit`, `run_job(..., exec=…, gate_runner=…)`), with `hunt.sync_scope` patched to
return a fixed dict. If driving `run_job` for a hunt kind turns out to be unreasonable, the minimum is
calling `pipeline.Job.index_hunt_findings` on a real or stub `Job` and asserting that it raises
`PipelineError`. Say in the PR body which version you built.

### F4. Findings lifecycle random walk (model-based-state-testing, stdlib form)
`FindingsLifecycleTests` uses `random.Random(<fixed seed>)` to run 300 steps against two projects
(`projA`, `projB`) of the same customer. The actions are: rewrite FINDINGS.md with a random subset of
titles, rename one title, empty the file, garble it, `set_status` to `drafted` or `submitted`,
`record_payout`, and `scrub_and_index`. After **every** step it checks:
1. No row that was ever `drafted` or `submitted`, or that has a payout, has disappeared.
2. Every `hunt_payouts.finding_id` points at an existing `findings` row.
3. An index call for `projA` never changes `projB`'s rows.

On failure the message prints the seed and the step list up to that point.

### F5. Known gaps written down as expected failures
Each is `@unittest.expectedFailure` with a `# B<n>: <one line>` comment above it, and each must
actually fail today:
- B7a: `allowed_hosts` admits an asset with `eligible_for_submission=false`.
- B7b: apex `example.com` is dropped.
- B7c: `HTTPS://API.X.TEST/` (uppercase scheme) is dropped.
- B7d: `api.x.test:8443` keeps its port.
- B8: a source-only fallback writes `"Any app published by X"` into hosts.
- B9: a scope dated 2020-01-01 with a no-op refetch is accepted. It should raise `HuntError`.
- B11: `policy_allows_automation("Automated scanning is prohibited.")` and `("Please do not run scanners")`
  return True.
- B12: verification `"Self (claimed)"` gives `verified = 1`.

## Acceptance criteria

Run everything from the worktree root `D:\factory\worktrees\internal-tests-hunt-layer-s`.

1. `tests/test_hunt.py` exists. Its first non-docstring import is `import _home`, and it imports only
   the stdlib plus `factory` modules (`grep -n "^import\|^from" tests/test_hunt.py`).
2. `python -m unittest tests.test_hunt -v` exits 0. Its summary shows `expected failures=8` and no
   `unexpected successes`.
3. The 8 expected-failure tests are exactly the ones in F5. Each has a `# B<n>` comment directly above it
   (`grep -n "expectedFailure" -B1 tests/test_hunt.py`).
4. `python -m unittest discover -s tests` exits 0 with at least 152 + (number of new tests) run and no new
   skips except node-guarded ones. Run on this PC, node tests are **not** skipped.
5. The test module never touches the real world: `grep -nE "D:/hackerone|D:\\\\hackerone|factory\.db\b" tests/test_hunt.py`
   finds nothing except inside `mock.patch` targets or assertions that the path is not used. Every
   TestCase that calls `sync_scope`, `scrub` or `scrub_and_index` patches `_recon_dir`, `fetch_scope` and
   `ocr_image`.
6. The B1 test: FINDINGS.md with `## Leak\n- severity: high` indexes one `lead` row with `verified = 0`,
   with no exception.
7. The B2 test asserts all five `_cents` values listed in F2 exactly.
8. The B3 test: a `submitted` finding renamed in FINDINGS.md still exists after re-index, and its payout
   row still joins to it. An empty FINDINGS.md deletes zero rows.
9. The B4 test: `scrub_and_index(conn, dir, customer="c", project="")` raises `HuntError`, and
   `projB`'s confirmed row is still there.
10. The B5 test (F3): with `tools/send.mjs` containing `api.hackerone.com`, `github.ship` is not called,
    and `hunt.SubmitFound` is a subclass of `hunt.HuntError`.
11. The B6 test is table-driven, with one row each for: root `submit.py`, `tools/x.ts`, `tools/x.cjs`, and
    `API.HackerOne.com`. Each row raises.
12. The B10 test is table-driven, covering every pattern in F2's B10 list. In each row the secret or
    username substring is absent from the output. A `.har` file under the project is rewritten by `scrub`.
13. The B13 test starts two `http.server`s on `127.0.0.1` with port 0. Server A (in scope as `127.0.0.1`)
    sends a 302 to `http://localhost:<B>/leak`, and server B is not in scope. Running huntreq on A gives
    exit 3, stdout contains `REFUSED`, and **server B logged zero requests**. A second case, a 302 from A
    to another path on A, is followed and exits 0.
14. `md5sum templates/hunt-*/tools/huntreq.mjs` prints one hash for all five files, and the B13 test runs
    against the `hunt-web-api` copy.
15. The F4 random walk runs 300 steps with a fixed seed and passes. Removing the B3 fix (revert locally,
    do not commit) makes it fail with the seed printed. Note the result in the PR body.
16. Every F1 regression test passes against the same code with only `tests/test_hunt.py` added, i.e. none
    of them depends on a fix.
17. `python -m unittest tests.test_hunt` finishes in under 30 s on this PC.
18. Ship hygiene (`worktree-dirty-before-ship`): `git status --short -- factory tests templates scripts skills`
    in the worktree is empty after the final commit, and `git diff --name-only main...HEAD` lists
    `tests/test_hunt.py`.
19. If Task 1's fallback was used, the first commit on the branch adds the hunt files **verbatim**:
    `git show <first>:factory/hunt.py | sha256sum` equals `sha256sum D:/factory/factory/hunt.py` (if
    `main`'s copy changed since, say so in the PR body). All fixes come in later commits.

## Builder task list

1. **Unblock.** Run `git -C D:/factory cat-file -e main:factory/hunt.py`.
   - If it exists, rebase this branch onto `main` and continue.
   - If not, copy **verbatim** from `D:\factory` into this worktree: `factory/hunt.py`, the one `db.py`
     line, the 33-line `pipeline.py` hunt diff (`git -C D:/factory diff factory/pipeline.py | git apply`),
     and `templates/hunt-*/`. Commit that alone as "import uncommitted hunt layer from main working tree
     (verbatim)". Run the full suite. It must still show 152 OK before you go on.
2. Write the F1 regression tests and run them. All green with no fixes (AC 16).
3. Write the F2 tests red, then make the fixes in `hunt.py`, `pipeline.py` (B5 only) and `huntreq.mjs`.
   Copy the fixed `huntreq.mjs` to all five templates.
4. Write the F3 pipeline wiring test.
5. Write the F4 random walk. Check that it catches a reverted B3 fix (AC 15).
6. Write the F5 expected failures and confirm the count is exactly 8.
7. Run the full suite, run the ship-hygiene check (AC 18), and write the PR body. List the bugs fixed (B1-B6,
   B10, B13), the bugs left as expected failures (B7-B9, B11, B12), and, if Task 1's fallback was used, this
   warning: "`main` has these files uncommitted. Commit or discard them in `D:\factory` before merging, or
   the merge will refuse to overwrite untracked files."

## Out of scope

- Fixing B7, B8, B9, B11 and B12. They stay as expected failures. Changing `allowed_hosts` changes what
  hunts may touch, and that needs its own review.
- Wiring `policy_allows_automation` into the pipeline.
- B6 string concatenation (`'api.'+'hackerone.com'`), or any other obfuscation detection.
- Redacting emails outside the four webmail domains (program contact emails must stay readable).
- `cli.py hunt …`, the web findings pages, `refresh_all`, and the weekly refresh. No tests or changes.
- Any real request to HackerOne, Bugcrowd or a program host. Any run of `h1scope.mjs` or `ocr.ps1`.
- Moving to pytest, Hypothesis, or a coverage tool.
- Committing to `main` or touching `D:\factory`'s working tree (read and copy only).

## Check on real programs (does not block this build)

- The first real `hunt-web-api` job after merge: `scope.json` is written, and an off-scope `huntreq` call
  is refused in the live project.
- A real program's SSO redirect gets the B13 refusal rather than a silent follow. Look at `requests.log`.
