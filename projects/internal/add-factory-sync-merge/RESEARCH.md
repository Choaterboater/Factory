# RESEARCH: `factory sync`, merging the two `registry.json` writers

Scout, 2026-12-22. Idea #35 (internal).

## Read this first (for plan and build)

1. **research/ came back empty.** Reddit and Bluesky returned 403, X and Firecrawl were skipped (no keys), and HN, GitHub and Stack Overflow returned 0 items (research/SOURCES.md). This is an internal plumbing job, so the evidence below comes from **the factory's own code and today's live data**, plus two web searches on existing JSON-merge tools. Every number below was measured today against `D:\factory`.
2. **The spec is cut off.** Idea #35's text in `factory.db` ends at "The command would:" and `meta` is `{}`. Don't guess at the missing bullets. The spec in the Recommendations section comes from what the data shows has to happen.
3. **Put the code in `factory/scanner.py` and register it through `scanner.register()`. Don't edit `factory/cli.py`.** `factory/cli.py` has uncommitted edits on `main` (artex, hunt, openhack and others, 25 dirty or untracked files under `factory/` and `tests/`), and build worktrees can't see them. `scanner.py` is clean on `main` and identical in this worktree. `cli.py` already calls `scanner.register(sub, include_serve=False)` (worktree `factory/cli.py:325`), so a `sync` subparser added in `register()` shows up as `factory sync` without touching `cli.py`. No top-level `sync` exists today. Only `artex sync` and `crm sync` do, and both are nested, so there's no clash.

## The problem, measured

Two writers, never merged:

| Writer | Where | What it does |
|---|---|---|
| CI `scan` job | `.github/workflows/factory.yml` (daily 07:17 UTC) | Fresh checkout, `python factory.py scan` (all periods, limit 25), `report`, then commits `registry.json` + `CATALOG.md` to `main` as `factory-bot` |
| Local daemon | `factory/daemon.py` `scout_job` → `scanner.cmd_scan(period="daily", limit=30)` | Rewrites `D:\factory\registry.json` in place and **never commits it** |
| Local `factory build` | `scanner.cmd_build` | Adds `recipe` (and `build_result` with `--run`) to entries. Only the PC ever runs this |
| Local web refresh | `scanner.Handler.do_POST /refresh` | Same as a full `scan` + `report` |

Readers that see only one side: `daemon.scout_job` (picks the day's top 5 risers from the **local** file), `web/app.py:625`, and `engines/managed.py:116` (uploads the **local** file as `catalog.json` to managed sessions). CI's `report` reads only the **CI** side.

Today's state (`git fetch`, then a key-level diff of the working file, `origin/main:registry.json` and `main:registry.json`):

| Measure | Value |
|---|---|
| Local working file / origin/main / local `main` (base) | 608 / 599 / 505 repos |
| Keys only local / only remote / shared / union | **41 / 32** / 567 / 640 |
| Keys deleted vs base, on either side | **0**. Neither writer ever removes a repo, so a union of keys is safe |
| Newest `last_seen`, local vs remote | 13:00 UTC vs 07:22 UTC (both today) |
| Shared keys with a different `first_seen` | **62**. Each side stamps its own "first seen" |
| Shared keys with different `periods` | **19**, e.g. local `['daily']` vs remote `['daily','weekly']`. The local daemon only scans `daily` |
| Shared keys with a newer `last_seen` | local 52, remote 58, tie 457 |
| Other fields that differ on shared keys | stars 91, stars_per_day 93, pushed_at 58, size_mb 29, description 8, topics 8, license 3, capabilities 2 |
| Local-newer entries with *fewer* stars | 1. Stars can drop, so "max stars" is the wrong rule |
| `recipe` / `build_result` | 56 / 0 on both sides, identical today. They come from the base, but only the PC produces new ones |
| Local `main` vs `origin/main` | **4 commits behind, 0 ahead** |

**Why local `main` is stuck:** `registry.json` is modified in the `D:\factory` working tree, and each of the 4 incoming CI commits rewrites it, so `git merge --ff-only origin/main` aborts with "Your local changes to the following files would be overwritten by merge". I reproduced this in a throwaway repo. The daemon re-dirties the file on every scan, so the PC can never fast-forward without discarding its own scan results. That's the root cause behind the "local `main` was stale" lesson from 2026-12-20/22. `CATALOG.md` is not dirty locally (the daemon doesn't run `report`), so only `registry.json` blocks.

## Who wants this and why

- **Scout (daily idea step).** `scout_job` ranks the local file, so today it can't see 32 repos CI found, and 19 repos are missing their weekly/monthly tags (the local scan is daily only). Ideas get filed from half a picture.
- **Atlas, Herald and anyone reasoning about `main` vs `origin/main`.** Local `main` stays behind until a human resolves `registry.json` by hand. Every ship-gap or ahead/behind count is wrong until then (memory, 2026-12-20).
- **The operator.** Right now `git pull` on the PC fails. The only ways out are "discard local scans" or "stash", and stash is shared across worktrees and sessions, so it's unsafe here.
- **Managed-engine sessions and the web dashboard.** They read the local file as "the catalog", so they miss the CI-only repos.
- **CI's `CATALOG.md`.** It never sees the 41 local-only repos, the local `manual` adds, or new recipes.

## Top pain points (each with evidence)

1. **Lost repos on each side:** 41 local-only and 32 remote-only keys. Evidence: the key diff above (two-writer-state-check skill; Scout memory 2026-12-22).
2. **The PC can't pull:** dirty `registry.json` blocks fast-forward, and local `main` is 4 behind. Evidence: `git rev-list --left-right --count main...origin/main` = `0 4`, plus the temp-repo repro.
3. **Wrong history fields:** `first_seen` differs on 62 repos and `periods` on 19. Taking either whole file wholesale throws one side's data away (the CI `weekly`/`monthly` tags, or the earlier local discovery dates).
4. **Local-only build data is at risk:** `recipe`/`build_result` are produced only by `factory build` on the PC. Any "take remote" resolution silently deletes them. They match today, so a careless fix would pass a smoke test and fail later.
5. **Line-based git merges corrupt the file:** `registry.json` is one big sorted, indented JSON object, and git's built-in `merge=union` is line-based, not JSON-aware ([git t6406-merge-attr test suite](https://code.googlesource.com/git/+/HEAD/t/t6406-merge-attr.sh); summary in [Suture's merge-driver guide](https://wyattau.github.io/suture/git-merge-driver.html)). Union-by-lines on two versions of one entry gives duplicate keys or invalid JSON.

Feature requests implied by the job text and the readers: one command, safe to run on a schedule, that leaves the PC with (a) an up-to-date `main` and (b) a `registry.json` that is a superset of both sides.

## Existing tools and approaches

| Option | What it does | Weakness for us |
|---|---|---|
| git `merge=union` in `.gitattributes` | Built-in. Keeps both sides' lines on conflict ([t6406](https://code.googlesource.com/git/+/HEAD/t/t6406-merge-attr.sh)) | Line-based. Produces invalid JSON or duplicate keys for edited entries |
| [bkad/git-json-merge](https://github.com/bkad/git-json-merge) ([npm](https://npmjs.com/package/git-json-merge)) | Custom 3-way JSON merge driver: `driver "git-json-merge %A %O %B"` | Node dependency (the factory is stdlib-only), generic field rules (no min `first_seen`, set-union `periods` or newest-`last_seen`-wins), still conflicts on scalar edits |
| [git-json-intellimerge](https://www.npmjs.com/package/git-json-intellimerge), [react18-tools/git-json-resolver](https://github.com/react18-tools/git-json-resolver) | Configurable JSON merge drivers with per-path strategies | Node again, and only work inside a `git merge`. They don't fix the "dirty file blocks fast-forward" problem, because no merge ever starts |
| [dulwich merge_driver example](https://sources.debian.org/src/dulwich/1.1.0-3/examples/merge_driver.py) | Python merge driver skeleton | An example, not a tool. Shows the `%O %A %B` contract a Python driver would follow |
| `jq -s '.[0] * .[1]'` | Deep merge where the right side wins | Right wins wholesale: loses `first_seen`, loses the other side's `periods`, can't pick the newer entry per key |
| `git pull --rebase` / `git stash` before pull | The usual "bot and human both push" advice (e.g. the [git-auto-commit-action](https://github.com/stefanzweifel/git-auto-commit-action) issue threads) | Rebase still conflicts on the JSON. Stash is shared across this machine's worktrees and sessions, so popping it is unsafe |
| Single writer (stop the daemon scanning, or stop CI scanning) | No merge needed | Loses something either way: CI gives free scans with the PC off, and the daemon gives `limit=30`, intra-day scans, `manual` adds and recipes |

Conclusion: nothing off the shelf both (a) knows our field semantics and (b) handles the dirty-working-tree fast-forward. A small stdlib function in `scanner.py` is the right size. Generic JSON drivers are the wrong layer.

## Recommendations (what we must build)

1. **A pure `merge_registries(a, b) -> (merged, stats)` in `scanner.py`**, with these per-field rules (all grounded in the table above):
   - keys: **union** (no side ever deletes)
   - `first_seen`: **min** (62 differ)
   - `periods`: **ordered set union** (19 differ)
   - `last_seen`: **max**
   - every GitHub-snapshot field (`stars`, `stars_per_day`, `description`, `license`, `topics`, `pushed_at`, `size_mb`, `capabilities`, `models`, `language`, `url`, `clone_url`, `created_at`): **taken from the side with the newer `last_seen`**. Don't max `stars`; stars can drop.
   - `recipe`, `build_result`: **keep whichever side has it**. If both have it, keep the one with the newer `build_result.ran_at`, else the local one.
   - unknown or future fields: kept from both, newer `last_seen` wins on collision. Never drop a field.
   - Tie on `last_seen`: deterministic (pick local), so a second run is a no-op.
   Required properties: idempotent (`merge(merge(a,b), b) == merge(a,b)`), key-set commutative, and output written through the existing `save()` (sorted keys, indent 2) so git diffs stay minimal. Read and write with explicit `encoding="utf-8"`.
2. **`factory sync` command flow** (registered in `scanner.register`, see "Read this first" item 3):
   1. `git fetch origin main`
   2. read the remote side with `git show origin/main:registry.json` (no checkout needed)
   3. merge it with the working file, in memory
   4. if `registry.json` is the only thing blocking: write the merged result to a temp file, `git checkout -- registry.json`, `git merge --ff-only origin/main`, then write the merged result back. If the fast-forward fails for another reason (other dirty files, diverged `main`), **restore the merged file anyway** and report why. Never stash, never reset, never touch other files.
   5. print a one-screen report: `+41 local-only, +32 remote-only kept; 62 first_seen kept earliest; 19 periods unioned; main fast-forwarded 4 commits; registry 640 repos`.
   Flags: `--dry-run` (print the report and write nothing), `--no-pull` (merge only, for when `FACTORY_HOME` isn't a git checkout; detect that and degrade to merge-only automatically), `--from FILE` (merge an arbitrary file, which also makes it testable without git).
3. **Opt-in `--push`, default off.** It commits the merged `registry.json` ("factory: sync registry") and pushes, so the next CI run starts from the union and `CATALOG.md` includes local repos. Keep it opt-in: the factory's rule is to push only when asked, and an unattended push from the PC can race the 07:17 UTC CI push (non-fast-forward). If push is rejected, re-fetch and re-merge once, then give up with a message. Don't force.
4. **Run it automatically before the daemon scans.** In `scout_job`, call the sync (merge and fast-forward, no push) before `cmd_scan`, wrapped in the same try/except event logging, so the daily idea ranking sees all ~640 repos. This touches `daemon.py`, which is **dirty on `main`**, so keep the change to one line and flag it for the ship step, or make it a follow-up (see the uncommitted-work-is-invisible-to-builds skill).
5. **Tests (stdlib `unittest`, as in `tests/test_scanner.py`, using `tests/_home.py` so nothing touches the real home):**
   - unit tests for each field rule, using fixtures shaped like today's data: a local-only key, a remote-only key, `first_seen` disagreement, `periods` disagreement, newer-side snapshot, stars dropping, `recipe` only on local, both sides with `build_result`, an unknown field
   - an idempotence test and a JSON round-trip through `save()`/`load()`
   - **one git-level test in a temp dir**: a bare "origin", a clone, a CI-style commit on origin, a dirty `registry.json` in the clone. Assert that sync fast-forwards `main` and the file afterwards is the union. Test the real git behaviour, don't assume it (Scout memory 2026-12-20: git exit codes don't always match the docs on git 2.55.0.windows.2).
6. **Optional follow-up, not in the MVP:** expose the same function as a git merge driver (`factory sync --driver %O %A %B` plus `registry.json merge=factory-registry` in `.gitattributes`) so manual `git merge` and rebase never produce a broken JSON. It needs `git config merge.factory-registry.driver` on each clone, including CI, which is why it's a follow-up.

## Out of scope, but noticed

- `factory/daemon.py:423` files trending ideas with `url=e.get("html_url")`, but `scanner.merge` stores the field as `url`, so every trending idea still gets `url: null` (the mismatch Scout found 2026-12-21; it's still on `main`). It's a one-word fix. File it separately rather than mixing it into this build.
- CI and the daemon scan different periods and limits (all/25 vs daily/30). That's the reason `periods` diverges, and it's fine once sync unions them.

## Sources

- research/SOURCES.md (all sources empty or failed for this topic)
- Local code: `factory/scanner.py` (`load`/`save`/`merge`/`cmd_scan`/`cmd_build`/`register`), `factory/daemon.py` `scout_job`, `factory/engines/managed.py:116`, `factory/web/app.py:625`, `.github/workflows/factory.yml`
- Local data: `D:\factory\registry.json` vs `origin/main:registry.json` vs `main:registry.json`, 2026-12-22 after `git fetch`; `factory.db` idea #35
- Web: [bkad/git-json-merge](https://github.com/bkad/git-json-merge), [git-json-merge on npm](https://npmjs.com/package/git-json-merge), [git-json-intellimerge](https://www.npmjs.com/package/git-json-intellimerge), [react18-tools/git-json-resolver](https://github.com/react18-tools/git-json-resolver), [dulwich merge_driver.py](https://sources.debian.org/src/dulwich/1.1.0-3/examples/merge_driver.py), [git t6406-merge-attr.sh](https://code.googlesource.com/git/+/HEAD/t/t6406-merge-attr.sh), [Suture git merge driver guide](https://wyattau.github.io/suture/git-merge-driver.html), [git-auto-commit-action issue #322](https://github-redirect.dependabot.com/stefanzweifel/git-auto-commit-action/issues/322)
