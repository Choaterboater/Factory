---
name: review-and-merge
description: Review a pull request, verify CI, and merge when green.
tags: [code review, testing, qa, ci]
---

1. `gh pr view <n> --json files,statusCheckRollup`; read the diff for logic errors.
2. Run the project's tests locally; fix small issues directly, otherwise request changes.
3. `gh pr merge <n> --squash --delete-branch` once all checks pass.
