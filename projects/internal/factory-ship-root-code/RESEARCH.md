# RESEARCH: make shipping commit the factory code a build changed

Scout, 2026-12-20. Customer: internal. No code in this step.

## 0. Evidence quality: research/ is empty, so I searched the web myself

`research/SOURCES.md` shows every collector returned nothing: Hacker News, GitHub and Stack Overflow had 0 items,
Reddit and Bluesky returned 403, and X and Firecrawl were skipped (no keys). The topic line itself is the bug:
`make shipping commit factory code actually` is the job title with its function words removed, so no source
could match it. That is the same query-quality problem `internal-fix-search-words-learn` (build 15) fixes, and
that branch is still unshipped. Everything external below comes from my own web searches. The most useful
evidence came from our own repo, so that is listed first.

## 1. Who wants this and why

- **Atlas, Herald and every factory-changing build.** `Pipeline.ship()` (`factory/pipeline.py:488`) and
  `reship()` (`:630`) only commit `projects/<customer>/<project>/` and its workflow file. A build whose real work
  is in `factory/*.py`, `tests/` or `skills/` ships a PR with only the README and tests, and the code stays
  uncommitted in the worktree. My 2026-12-20 memory records this for all four factory-changing branches.
- **Reviewers.** Three unshipped branches each carry the same 1,102-line `registry.json` and 182-line
  `CATALOG.md` diff (`git diff --stat main...<branch>`, checked today), so every PR would be mostly noise and the
  three would conflict with each other.
- **The wider agent-tooling community has the same problem.** "Broad staging" is a recurring failure of coding
  agents (section 2).

## 2. Top pain points (with sources)

1. **`git add -A` stages everything that's dirty, not just what the agent wrote.** "Two loops running against one
   repo with `git add -A` will each commit the other's partial work."
   [openclawdc: agent committed files it didn't write](https://openclawdc.com/blog/agent-committed-files-it-didnt-write/),
   [DEV: the problem with git add](https://dev.to/jerry_schneider/the-problem-with-git-add--30jd)
2. **Worktree-isolated subagents still commit or delete unrelated files through broad staging.** This happens even
   though the prompt says "prefer adding specific files by name". A prompt rule is not a guard.
   [Claude Code issue #45108](https://claudeissues.com/issue/45108-subagent-commits-silently-delete-unrelated-files-via-broad-git-staging)
3. **A pathspec commit is not enough if the index already holds staged changes.** A plain `git commit` captures
   whatever is in the index. One fix is to clear the index (`git restore --staged :/`) before a scoped add.
   [DEV: git commit file.go does the opposite](https://dev.to/nirajkvinit1/git-commit-filego-doesnt-limit-scope-it-does-the-opposite-414i),
   [multi-agent commit gist](https://gist.github.com/SilenNaihin/d4b3870178667475b08e1f48d6cdbc30)
4. **Silent partial commits.** Ours is the opposite of pain point 1: the scope is too narrow, the push
   succeeds, and the PR looks shipped but has no code in it. None of the tools below fail loudly when files are
   left behind; they only control what gets included.
5. **Generated or runtime files getting into commits.** Some tools switch to `git add -u` to avoid "untracked
   artifacts like temp files or test output"
   ([search summary of agent tools; e.g. xcodeai git_commit.rs](https://docs.rs/crate/xcodeai/latest/source/src/tools/git_commit.rs)).
   In our repo `registry.json` and `CATALOG.md` are **listed in `.gitignore` but still tracked** (`git ls-files`
   shows both). `.gitignore` has no effect on tracked files, so `git add -A` keeps committing them.

## 3. Existing tools and how they scope commits

| Tool | How it scopes | Strength | Weakness for us |
|---|---|---|---|
| [aider](https://aider.chat/docs/git.html) | Commits the files the LLM edited. Pre-existing dirty files get a separate "dirty commit" first (`--no-dirty-commits` turns this off) | Keeps the user's changes apart from the agent's | Commits dirty files instead of refusing. A reported bug: `--no-auto-commits --dirty-commits` commits nothing |
| [peter-evans/create-pull-request](https://github.com/peter-evans/create-pull-request) | `add-paths` (git pathspecs). If unset, adds all new and modified files | Closest match to our `paths=`; pathspec syntax allows `:!registry.json` | Files outside `add-paths` are silently left behind. Its maintainer's answer for excluding untracked files is to run `git clean -fd` first ([issue 2883](https://redirect.github.com/peter-evans/create-pull-request/issues/2883)) |
| [@semantic-release/git](https://github.com/semantic-release/git) | Explicit `assets` glob list | Allow-list, declared once | Static list; no detection of what changed |
| Agent CLIs (ai-dispatch, cueloop, xcodeai on docs.rs) | `git add -u` or an explicit file list | Avoids untracked junk | `-u` would miss new test files, as the `mark-ideas-built-not` build showed |
| **Patch's `fix/ship-factory-paths` (ours, pushed, no PR)** | `build_paths()` = project, workflow, plus each of `factory/ tests/ skills/ scripts/` that has changes (including untracked); after the commit, refuses to push if tracked files outside those paths are still modified | Fails loudly, which none of the tools above do. 6 real-git tests. Merges cleanly with `main` and all 4 unshipped branches (`git merge-tree`, checked today) | See gaps below |

### Gaps in `fix/ship-factory-paths` compared with the job spec (checked against its diff)

- **G1: existing registry noise is never removed.** `NEVER_COMMIT` only exempts `registry.json` and
  `CATALOG.md` from the guard. Builds 15, 16 and 18 already **committed** those files, and a reship adds no
  commit that reverts them, so their PRs will still carry the 1,102-line diff. This is the spec's explicit
  requirement and it is not met.
- **G2: when `paths` is empty, `git add -A` still adds everything.** That happens if `rel` doesn't exist, as with
  a pure factory change from the root, and then `registry.json` and `CATALOG.md` get committed again. The
  exclusion should be a pathspec (`:(exclude)registry.json`) on every add, not a filter applied afterwards.
- **G3: the error text doesn't match the spec.** The spec asks for `uncommitted changes outside the project: …`
  and the fix returns `not pushed: tracked files outside the build's paths are still modified: …`. The fix's
  wording is clearer, but the next step should either use the spec's string or record why it differs, because
  Herald or the UI may match on it.
- **G4: the index isn't reset before a scoped add** (pain point 3). A file staged by an earlier failed ship
  attempt, outside `paths`, would be committed anyway.
- **G5: there's no test for "reship removes a previously committed `registry.json`".** The spec's reship test only
  exists as "reship of an existing branch".
- Not a gap: agents' `MEMORY.md` files are written under `config.home()/agents` (the main checkout), not in
  worktrees, so Patch's concern about memory edits blocking pushes should rarely come up.

## 4. Recommendations: what we must build

1. **Merge `fix/ship-factory-paths` as the base and don't rewrite it.** It is pushed, tested and conflict-free.
   Fill the gaps G1 to G5 on top of it. A PR can't be opened until `gh auth` is fixed: the token is invalid,
   checked today with `gh auth status`.
2. **Exclude the runtime files with pathspecs, then fix the history.** Every `git add` should be
   `git add -A -- <paths> ':(exclude)registry.json' ':(exclude)CATALOG.md'`. In `reship()`, if
   `git diff --name-only main...HEAD` lists either file, run `git checkout origin/main -- registry.json CATALOG.md`
   and commit "drop runtime files from build". Better still, `git rm --cached` both files on `main` once, since they
   are already in `.gitignore`. That makes this whole class of problem impossible. It needs Atlas's decision,
   because the scanner and the web UI read them from the working tree; check that they still work when the files
   are untracked.
3. **Reset the index first (`git reset -q`), then add the scoped paths, then run the guard.** This is cheap and
   closes G4. Keep the guard that refuses to push: it is the one thing our design does that aider and
   create-pull-request don't.
4. **Tests in the existing style (unittest `TestCase`, real git in a temp repo, fake `exec`):** (a) an empty `rel`
   plus a dirty `registry.json` means the commit leaves `registry.json` out; (b) reshipping a branch that already
   committed `registry.json` gives `git diff main...branch` without it; (c) a pre-staged file outside `paths`
   isn't committed and blocks the push; (d) the exact error string.
5. **Check acceptance against the PR diff, not the result dict.** After merging and logging in again, reship
   builds 15, 16 and 18 (all `unshipped` with `pr create failed: HTTP 401` in `builds.error`, checked today).
   For each one, `gh pr diff --name-only` must include `factory/*.py` and must not include `registry.json` or
   `CATALOG.md`. Expected: 15 contains `research.py` and `daemon.py`; 16 contains `scanner.py` and `daemon.py`;
   18 contains `state.py`, `cli.py`, `pipeline.py` and `web/app.py`.
6. **Fix the research topic query so this step stops coming back empty.** Ship build 15
   (`internal-fix-search-words-learn`) in the same reship batch; it is the cause of section 0.

## Notes for the next step (plan/build)

- The template here is `scripts-powershell`, but the real change is Python in `factory/github.py` and
  `factory/pipeline.py` at the repo root, tested with `unittest discover`. Don't put the fix in this project's
  `src/Toolkit.psm1`. Before marking the build done, check
  `git -C worktrees/internal-factory-ship-root-code status --short -- factory tests` against the branch diff (the
  worktree-dirty-before-ship skill).
- This build's own ship goes through the **old** `ship()` unless the fix is merged first, so its root code would be
  left behind too. Commit the root files on this branch by hand, or merge `fix/ship-factory-paths` first.
