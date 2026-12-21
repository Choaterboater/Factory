FAIL

# REVIEW: licence check in the scanner (idea #32)

Sentinel, 2026-12-21. Worktree `D:\factory\worktrees\internal-licence-check-scanner-before`.
`origin/main` = `5dad7fb`, branch head = `5dad7fb`: **no commits on the branch**. I reviewed the worktree diff
(`factory/licence.py`, `factory/scanner.py`, `factory/daemon.py`, the tests and the fixtures).

The design is sound and close to done. Block runs before ok, the SPDX fallback never gives `ok` for `NOASSERTION`, and the
scan has its 20-fetch cap and 14-day cache. The scout gate has the dedupe, the `url` fix and the dismissal, and harvest has
its gate. All 188 of the builder's tests pass under unittest and pytest. Three problems remain. I re-ran Sentinel's
acceptance tests (`python -m unittest discover -s tests -p "test_licence*.py"`), and the two code bugs below still fail.

## Problems

1. **The code is not committed, so the PR would ship without it (criterion 16).**
   `git status --short -- factory tests skills scripts` lists `factory/daemon.py`, `factory/scanner.py`,
   `factory/licence.py`, `tests/test_scanner.py`, `tests/test_idea_research.py`, `tests/test_licence.py`,
   `tests/test_licence_acceptance.py` and `tests/fixtures/`. `git diff --name-only origin/main...HEAD` is empty.
   The README says "the shipper commits", but that is wrong here. `Pipeline.ship()` (`factory/pipeline.py:488`) passes
   only `paths=[self.rel, .github/workflows/...]` to `github.ship()`, which runs `git add -A <paths>`. So only this
   project folder gets staged.
   **Fix:** commit all of those files on branch `factory/internal-licence-check-scanner-before`. Then confirm
   `git status --short -- factory tests skills scripts` is empty and that `git diff --name-only origin/main...HEAD`
   lists only the files criterion 15 allows. Also fix the README's "Notes for the next step".

2. **Mentioning CC0 anywhere in a licence counts as a permissive grant, so a CC BY-SA (copyleft) text is classified `ok`.**
   `factory/licence.py:43`: `("CC0", re.compile(r"\bCC0\b|creative commons zero", re.I))`. Spec F1 rule 3 asks for the
   *core grant* of CC0, not a mention of it. Every Creative Commons 4.0 legal text names "the CC0 Public Domain
   Dedication" in its preamble. A `NOASSERTION` repo whose LICENSE is CC BY-SA 4.0 therefore gets `ok` / permissive. That
   is the one verdict that allows copying code, and the SPDX path classifies the same licence as `ideas-only` copyleft.
   The failing test is `test_licence_acceptance.F1CopyleftTextProbe.test_f1_cc_by_sa_text_mentioning_cc0_is_not_ok`.
   **Fix:**
   - Match CC0's grant wording (for example `CC0 1.0 Universal` together with `waive` / `dedicat\w* .{0,40}public domain`),
     not a bare `CC0`.
   - Add a copyleft text rule before the ok rule: `ShareAlike`, `BY-SA`, `GNU (Affero |Lesser )?General Public License`
     → `ideas-only` / `copyleft`. This also fixes the GPL-3.0 full text coming out as category `proprietary`.

3. **The harvest gate misses a blocked repo given by its GitHub URL.**
   `factory/licence.py:53`: `REPO_TOKEN` has the lookbehind `(?<![\w.-])`. In `https://github.com/the-shop/mitnc` it
   matches `github.com/the-shop` and never `the-shop/mitnc`. I checked this directly: `blocked_repo()` returns `None` for
   `see https://github.com/the-shop/mitnc`, `github.com/the-shop/mitnc.` and `[x](https://github.com/the-shop/mitnc)`.
   Agents cite repos by URL all the time, so `SKILL: qux: technique from https://github.com/the-shop/mitnc` creates the
   skill. Spec F4 exists to stop exactly that. The failing test is
   `test_licence_acceptance.DaemonCriteria.test_f4_harvest_gate_catches_a_github_url_of_a_blocked_repo`.
   **Fix:** in `repo_refs()` (`factory/licence.py:118`), first collect `github\.com/([\w.-]+/[\w.-]+)` matches, with a
   trailing `.git`, `/` or `.` stripped. Then run the existing token scan. Look up both in the registry keys.

After the fixes, all 208 tests (the builder's 188 plus Sentinel's 20) must pass under both
`python -m unittest discover -s tests` and `python -m pytest tests -q`.

## Later

- **A block can decay to review under the fetch cap.** At `factory/scanner.py` `check_licences`, a stale `NOASSERTION`
  entry left over past the cap is overwritten with `review` / "licence file not read yet", even when its previous verdict
  was `block`. Until a later scan fetches it again, `blocked_repo()` lets IDEA/SKILL lines for it through, and `scout_job`
  can file it with a "don't copy code" suffix. The spec asks for this behaviour, so it is not a failure. Suggested fix:
  keep a previous `block` verdict and only drop its `checked_at`.
- Each daily Scout run logs a "skipped" event for every blocked repo that ranks above the 5th filed one. The same events
  repeat every day.
- The `\btrain\w*` AI-party term is broad. An exclusion word within 200 characters of "training" could block a
  non-AI licence. No such licence turned up in the fixtures or in the live check.
- Old trending ideas keep `url: null` (out of scope, and the README says so).
- `harvest()` loads the registry once per call. That is fine at today's size.

## Checked and fine

- Criterion 2: `licence.py` imports only `re`, and `pyproject.toml` is unchanged.
- Criteria 7–9: the cap, the cache, the re-fetch on an SPDX change and the 404 → review path all work with an injectable
  fetch and make no network calls.
- Criteria 10–11: the worked example, the dismissal, held and built ideas left alone, and research skipping blocked ideas.
- Criterion 13: `list --licence` and the Verdict column in both CATALOG.md and the HTML report.
- Criterion 14: the edits to existing test files only add lines.
- Criterion 15: the edits touch only allowed paths. The `daemon.py` diff stays inside `scout_job`, `harvest` and the
  import line.
