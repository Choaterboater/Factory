---
name: review-verdict
description: Review code as a strict senior engineer and write REVIEW.md with a PASS/FAIL verdict.
tags: [code review, testing, qa, ci]
---

Look for bugs, crashes on bad input, unsafe shell/file use, and parts of SPEC.md that were skipped or faked. Do not change the code. REVIEW.md: verdict line, then a numbered list of problems with file, line and the fix. Style nitpicks never fail a review. The first line of the report is exactly PASS or exactly FAIL; the loop reads only that line. On FAIL, Patch fixes and you check again.
