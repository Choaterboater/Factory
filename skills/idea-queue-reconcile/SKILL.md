---
name: idea-queue-reconcile
description: before filing ideas, run `factory ideas --reconcile` so `ideas.status` follows `builds`. An idea is `built` only when a build of its task has a `pr_url` or is merged; a finished build without a PR makes it `unshipped` (not delivered; ship it from its build page). Ideas with no build row are left alone. Dismiss anything that isn't a product. Ideas that Atlas has put on hold get a hold flag, so automation that picks up "new" ideas skips them. This keeps the daily research step and `atlas_job` from working on stale rows.
tags: [scout]
---

Before filing ideas, run `factory ideas --reconcile` (not hand SQL). It looks at every idea that is `built` or
`unshipped` and sets it from the builds of its task:

- `built`: some build of the task has a `pr_url`, or is merged (`merged = 1`). Only this counts as delivered.
- `unshipped`: the latest build finished (`pass`, `pass-with-notes` or `unshipped`) but no build has a PR.
  The work exists but is not on GitHub; open `/builds/<id>` and press Ship. A done task alone does not make
  an idea `built`.
- No build row for the task (legacy, pre-pipeline ideas): left as it is.

It prints one line per change (`#8 built -> unshipped`) and `N ideas changed`; a second run prints
`0 ideas changed`. List the waiting ones with `factory ideas --status unshipped`.

Dismiss anything that isn't a product. Ideas that Atlas has put on hold get a hold flag, so automation that
picks up "new" ideas skips them. `unshipped` never counts as `new`. This keeps the daily research step and
`atlas_job` from working on stale rows.
