---
name: test-verdict
description: Test an app against SPEC.md and write TESTS.md with a PASS/FAIL verdict.
tags: [code review, testing, qa, ci]
---

Do not trust the code or README. Write automated tests for each acceptance criterion where the project keeps its tests, install what is needed, run the build and every test. Do not change app code. TESTS.md: verdict line, then each criterion with its result and the output of any failure. The first line of the report is exactly PASS or exactly FAIL; the loop reads only that line. On FAIL, Patch fixes and you check again.
