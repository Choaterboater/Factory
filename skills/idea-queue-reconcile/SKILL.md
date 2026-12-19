---
name: idea-queue-reconcile
description: before filing ideas, join `ideas` against finished `tasks`. Set each idea that a done task covers to `built` with its `task_id`; dismiss anything that isn't a product. Ideas that Atlas has put on hold get a hold flag, so automation that picks up "new" ideas skips them. This keeps the daily research step and `atlas_job` from working on stale rows.
tags: [scout]
---

before filing ideas, join `ideas` against finished `tasks`. Set each idea that a done task covers to `built` with its `task_id`; dismiss anything that isn't a product. Ideas that Atlas has put on hold get a hold flag, so automation that picks up "new" ideas skips them. This keeps the daily research step and `atlas_job` from working on stale rows.
