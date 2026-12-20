# Build notes: factory ship-audit (Bolt, 2026-12-20)

## Result

`python -m unittest discover -s tests` from the repo root: **Ran 172 tests, OK (skipped=1)**. That is the
152 existing tests plus the 20 in `tests/test_ship_audit.py`. The two existing reship tests (criterion 17)
pass unchanged.

## Observation against the real home (read-only, 2026-12-20, not a test)

`FACTORY_HOME=D:\factory python -m factory ship-audit` exited **1**:

```
base: origin/main
gh auth: signed out (- The token in default is invalid.)
#19 unshipped factory/internal-factory-ship-root-code ahead=5 behind=0 merge=clean dirty=0 pr=- OK
#18 unshipped factory/internal-mark-ideas-built-not ahead=2 behind=1 merge=clean dirty=0 pr=- OK
#17 unshipped factory/internal-factory-status-light ahead=2 behind=2 merge=clean dirty=0 pr=- same-branch=#4 OK
#16 unshipped factory/internal-spam-filter-into-scanner ahead=3 behind=1 merge=clean dirty=0 pr=- same-branch=#14 OK
#15 unshipped factory/internal-fix-search-words-learn ahead=2 behind=1 merge=clean dirty=0 pr=- OK
#14 unshipped factory/internal-spam-filter-into-scanner ahead=3 behind=1 merge=clean dirty=0 pr=- same-branch=#16 SUPERSEDED by #16
#13 unshipped factory/nes-project-nes-cart-jukebox ahead=1 behind=2 merge=clean dirty=0 pr=- same-branch=#6,#7 OK
#12 unshipped factory/internal-shop-status-panel ahead=1 behind=2 merge=clean dirty=0 pr=- OK
#11 unshipped factory/internal-windows-admin-mcp ahead=1 behind=2 merge=clean dirty=0 pr=- OK
#10 unshipped factory/internal-model-safety-check ahead=1 behind=2 merge=clean dirty=0 pr=- OK
#9 unshipped factory/internal-ha-mqtt-button ahead=1 behind=2 merge=clean dirty=0 pr=- OK
#8 unshipped factory/internal-nes-pad-usb ahead=1 behind=2 merge=clean dirty=0 pr=- OK
#7 pass factory/nes-project-nes-cart-jukebox ahead=1 behind=2 merge=clean dirty=0 pr=https://github.com/Choaterboater/Factory/pull/29 same-branch=#6,#13 INFO
#5 pass factory/internal-notes-mcp ahead=1 behind=25 merge=clean dirty=0 pr=https://github.com/Choaterboater/Factory/pull/22 same-branch=#2 INFO
#4 pass factory/internal-factory-status-light ahead=2 behind=2 merge=clean dirty=0 pr=https://github.com/Choaterboater/Factory/pull/23 same-branch=#17 INFO
#3 pass factory/internal-disk-report ahead=1 behind=25 merge=conflict dirty=0 pr=https://github.com/Choaterboater/Factory/pull/19 INFO
  conflict: projects/internal/disk-report/tests/Acceptance.Tests.ps1
#1 pass factory/internal-shortlinks-api ahead=1 behind=25 merge=clean dirty=0 pr=https://github.com/Choaterboater/Factory/pull/19 INFO
needs a person: yes
```

This is what the spec expected. 16 is actionable, 14 is superseded by 16, and 3 conflicts but is INFO. The only
reason for exit 1 is the gh 401. No unshipped build is dirty or conflicting today, so after `gh auth login`
the daemon would ship 11 builds (every actionable row except superseded 14).

## Deviations from the spec, and why

- **The test exec fakes `git push` as a success instead of returning `(False, "blocked in tests")`.** With push
  refused, `github.ship()` stops before `gh pr create`, so criteria 12, 13 and 14 (`pass` with a `pr_url`) could
  not be met. The push is still never forwarded to git. `tearDown` asserts for every recorder that no `gh`,
  `push` or `fetch` call reached `github.run`. `git fetch` is still refused.
- `audit()`/`audit_build()`/`base_ref()` take `exec=None` and look up `github.run` at call time, so the CLI
  test can patch `github.run` and the CLI never touches the real `gh`.
- `check_github()` calls `reship(..., force=True)` for rows it has just audited as clean, so it doesn't audit
  them twice. A manual `factory ship <id>` and the build page's button still audit first.
- `needs-rebase` builds are audited again at **every sign-in transition**, as R7 says, not on every periodic
  check. Feature 3's "every check" was read through R7.
- `.factory/project.json` was added so the gates run the factory suite from the repo root:
  `cd ../../.. && python -m unittest discover -s tests`.

## Merge-tree check (step 7)

Run against a temporary commit object of this change. The temporary index moved no refs.

- `origin/main`: clean.
- `factory/internal-factory-ship-root-code` (build 19): clean.
- `factory/internal-mark-ideas-built-not` (build 18): **conflict in `factory/pipeline.py`**, on the
  `SHIPPED`/`BUILT` lines. Build 18 replaces them with `state.SHIPPED`/`state.FINISHED`. Whoever merges second
  must add `"needs-rebase"` to `state.FINISHED`. Build 18 also flips ideas to `unshipped` until there is a PR,
  so check that `idea_delivery` treats `needs-rebase` like `unshipped`. The CSS rule was moved to avoid a second,
  trivial conflict in `style.css`.

## Files the shipper must commit (outside this folder)

```
factory/shipaudit.py              (new)
tests/test_ship_audit.py          (new)
factory/cli.py
factory/daemon.py
factory/github.py
factory/pipeline.py
factory/web/static/style.css
factory/web/templates/build.html
```

Criterion 20: `git status --short -- factory tests skills scripts` lists exactly these 8 files until they are
committed. The default ship step only adds `projects/internal/factory-ship-audit/`, so it must add them
explicitly.
