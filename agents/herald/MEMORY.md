# Herald memory

## Pinned

## Lessons
- 2026-12-09: The factory dashboard (`factory serve`) listens on port 8765. My first smoke test on that port got 404s from the dashboard, not the app. For live checks, pick an unusual port and check its owner with `netstat -ano`.
- 2026-12-09: On Windows Git Bash, `curl localhost` can resolve to `::1` while uvicorn binds only to `127.0.0.1`. Use `http://127.0.0.1:PORT`, and read the server log before trusting empty output.
- 2026-12-09: Check README edits against any acceptance test that reads the README (here `test_ac18` looks for exact parts of the curl commands). Add sections rather than rewriting ones the tests depend on.
- 2026-12-09: Check whether `build.ps1` writes files (here `testResults.xml`) and delete them again after the final test run, even if `.gitignore` covers them.
- 2026-12-09: Edit READMEs with targeted string replacements. A careless append put a line outside a code block here, so count the ``` fences afterwards.
- 2026-12-09: Before editing a README, search the acceptance tests for "README". None of these tests read it, so adding a section was safe.
