PASS

# REVIEW: tests for the hunt layer's safety guards (idea #34 / task 218 / build 23)

Sentinel, 2026-12-21. I reviewed the working tree at the worktree root against SPEC.md. I diffed
`factory/hunt.py` and the `pipeline.py` hunt diff against the originals in `D:\factory`, and diffed
`huntreq.mjs` against the original with line endings normalised.

Re-run here: `python -m unittest tests.test_hunt` gave **51 tests, OK (expected failures=8)** in 6.3 s.
`python -m unittest discover -s tests` gave **220 tests, OK (skipped=1, expected failures=9)**; the skip is
the baseline one. All five `huntreq.mjs` copies have md5 `12db8ca7…`.

No blocking problems found.

What I checked in the code:
- **B1/B2** (`hunt.py` `upsert_finding`, `_cents`): there's an empty-word guard. The `Decimal` parse uses only
  ASCII digits, so `int()` never sees non-ASCII digits, and the `k` suffix applies only right after the number.
  `_cents` can't raise on any string.
- **B3/B4** (`scrub_and_index`): an empty `project` raises before `assert_no_submit`, `scrub` or any delete
  runs. The delete is scoped by `customer`+`project`, to `lead`/`confirmed` rows with no payout, and is
  skipped when nothing parses. The `LIMIT 1` fallback is gone.
- **B5** (`pipeline.py` `index_hunt_findings`): `SubmitFound` is caught before the generic `HuntError` and
  raises `PipelineError`. `index_hunt_findings()` runs before `self.ship()`, so ship is never reached. Other
  hunt errors still only warn.
- **B13** (`huntreq.mjs`): it uses `redirect: 'manual'`. It resolves `Location` relative to the current hop
  and checks the protocol and `allowed()` (bans included) **before** the next fetch. It exits 3 with `REFUSED`,
  has a 5-hop cap, and throttles per hop. `headers` is the same object as `init.headers`, so dropping
  credentials when the origin changes really does take effect.
- The tests patch `_recon_dir`, `fetch_scope` and `ocr_image`, and use temp DBs and `127.0.0.1:0` servers only.

## For the shipper: required before the PR (AC 18 and AC 19 are not met yet)

Nothing is committed on this branch, and these steps belong to the shipper. This is not a review failure,
but if it's skipped the PR ships **no code**: `ship()` only stages `projects/…`.
1. Make the first commit the verbatim import, exactly as README "For the shipper" §1 describes. Check that its
   `hunt.py` sha256 matches `D:\factory\factory\hunt.py` (`35dcd9da…4c48dbda`).
2. Make the second commit the fixes plus `tests/__init__.py`, `tests/test_hunt.py` **and**
   `tests/test_hunt_acceptance.py` (Sentinel's tests; without the last one the suite count in TESTS.md is wrong).
3. `git status --short -- factory tests templates scripts skills` must be empty, and
   `git diff --name-only main...HEAD` must list `tests/test_hunt.py`.
4. Use the PR body from README §3–4, including the warning about uncommitted files on `main`.

## Later

- **S1 (from TESTS.md): the root scan reads the factory-written `scope.json`.** Since B6, a program whose
  per-asset `instruction` text contains a `BANNED` needle (e.g. `hackerone.com/reports/123`, `/reports.json`)
  raises `SubmitFound`, and since B5 that ends the build with no PR. It fails closed with no leak or data loss.
  I checked all 8 programs under `D:/hackerone/recon/programs` (read-only, through `_read_scope`/`_nodes`), and
  none of them trips it, so this is a rare edge case for now. Fix: skip `scope.json` (and other factory-written
  root files) in `assert_no_submit`'s root scan in `factory/hunt.py`, then remove the `expectedFailure` on
  `test_s1_…` in `tests/test_hunt_acceptance.py`.
- Matching without regard to case means an in-scope app's own `createReport`/`submitReport` API name in a
  repro script blocks ship (fails closed). If that happens, consider anchoring those two needles to HackerOne
  or Bugcrowd hosts.
- The B10 `Authorization` pattern also redacts the next word in prose ("Authorization: none required" becomes
  "Authorization: <redacted> required"). This is cosmetic.
- `scrub` now rewrites `.py` repro scripts in place. Path rewrites in them are cosmetic, but a repro that
  needs a real `/home/<user>` path would change behaviour on the human's machine.
- `upsert_finding` matches on `(customer, title)` only. Two projects that use the same title share one row.
  This predates the change and is outside the SPEC.
- The `huntreq.mjs` copies are CRLF in the working tree (the original is LF). `core.autocrlf=input` stores LF,
  so the committed bytes stay the same everywhere.
