PASS

# REVIEW: shipping commits the factory code a build changed

Sentinel (review), 2026-12-20. Reviewed against SPEC.md. Diff base is `origin/main` (2b3a237). Local `main` (883e206) is
two daily-scan commits behind it, so `main...HEAD` also lists `registry.json`/`CATALOG.md`. Those are not branch content.

Branch diff vs `origin/main`: `factory/github.py`, `factory/pipeline.py`, `tests/test_ship_paths.py`,
`tests/test_ship_paths_qa.py`. The project folder and its workflow file are untracked and left for the shipper, as
the README says.

## What I checked

- `python -m unittest discover -s tests` from the repo root: **Ran 179 tests, OK (skipped=1)**. That is at least
  163, so criterion 2 is met.
- `github.ship()`: the index is cleared, then `paths` (or `.`) is staged, then each NEVER_COMMIT file is unstaged.
  Next, `_revert_runtime_files` stages the merge-base copy of any runtime file the branch changed. It resolves
  `origin/<base>` before `<base>`, and when the branch added the file it falls back to `rm --cached`. Then it
  commits and runs the guard. The guard runs before the "disabled" check and before any `git push` or `gh` call,
  uses the exact error prefix the job asks for, caps the list at 20 names, and skips NEVER_COMMIT files and
  untracked files. `_under` matches whole path segments, so `thing-old` is not treated as part of `thing`.
- `Job.ship()` and `reship()` both call `github.build_paths(...)` with the same workflow path as before. A guard
  error becomes `unshipped` with `builds.error` in both places: `Job.finish` at `factory/pipeline.py:572`, and the
  `problem` branch of `reship()`. `pr_url` stays empty, so the build can be reshipped later.
- The pipeline writes nothing tracked outside the project folder during a normal build. `.factory/pr.json` is
  under `rel`, and agent memory and skills live in `config.home()`, not in the worktree. So the guard won't block
  ordinary builds. It only fires when an agent really did leave changes in `agents/`, `docs/`, root files and so on,
  which is what the job wants.
- TESTS.md: 11 of 11 planted bugs were caught. Every criterion from 1 to 14 passes. Criterion 14 is checked against
  `origin/main` (see the note above). The scaffold is unchanged.

## Problems

None.

## Later

- Feature 2 asked for `":(exclude)…"` pathspecs. The code uses `git add` and then a per-file `git reset`, with a
  comment explaining that git 2.55 skips untracked dirs when exclude pathspecs are used. The result is the same and
  the tests cover it. Update SPEC.md's wording if anyone re-reads it.
- `changed()` ignores a failed `git diff`. If git fails at that point, the guard reads "nothing left" and lets the
  push go ahead. It could treat a failed listing as an error instead (`factory/github.py`, `changed()`).
- When the guard fires, the ship commit has already been made locally. That's harmless, because the next reship adds
  another commit on top, but the branch can collect several ship commits.
- `_revert_runtime_files` uses `git checkout <mb> -- <f>`, which also overwrites the worktree copy. That is safe today
  because the live copies are read from `config.home()`. Re-check this if the scanner ever reads from the worktree.
- Out of scope, but worth filing: untrack `registry.json`/`CATALOG.md` on `main` (`git rm --cached` + `.gitignore`).
- After the merge (needs `gh auth login`): reship builds 15, 16 and 18. Check that each `gh pr diff --name-only`
  lists `factory/*.py` and neither runtime file. First check that the other unshipped worktrees are clean under
  `factory tests skills scripts`. If they aren't, the guard will now refuse to push them.

## For the next step

The root code is committed on the branch. The shipper only needs to add `projects/internal/factory-ship-root-code/`
and `.github/workflows/internal-factory-ship-root-code.yml`. Before trusting any `main...HEAD` output, fast-forward
the local `main` or compare against `origin/main`.
