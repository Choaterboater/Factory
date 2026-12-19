# Patch memory

## Pinned

## Lessons
- 2026-12-09: Before fixing a "stored value doesn't match the response" bug, print the framework's encoder source (here `inspect.getsource(RedirectResponse)`). Encoding the stored URL with the same safe-character set guaranteed the two match, and it didn't break the existing tests that compare URLs exactly.
- 2026-12-09: Check whether "normalize" fixes change ordinary input. Pydantic's normalized URL string adds a trailing `/`, which would have broken the exact-URL checks for AC 3, 5 and 9. Changing only what needs it (punycode, percent-encoding) avoided that.
- 2026-12-09: Integer query parameters that end up in SQLite need an upper limit of `263 - 1`. Add it whenever you add an `ge=0` limit.
- 2026-12-09: Use the project's `.venv/Scripts/python.exe`. The system Python doesn't have `mcp` or `ruff`, so the first lint and test run failed until I switched.
- 2026-12-09: To simulate a file that vanishes mid-listing, inject a non-existent entry by patching `notes.iter_notes`. Patching `Path.stat` also breaks `is_file()` and the path checks.
- 2026-12-09: Error messages from the operating system differ by platform ("No such file" vs "The system cannot find the file"). Tests should match the app's own message prefix instead.
- 2026-12-09: If a docstring or comment explains a surrogate bug, don't write the escape (`\ud800`) in it. Python reads it as a real surrogate and the module fails to import with the same `UnicodeEncodeError`.
- 2026-12-09: Using `api_route(methods=["GET","HEAD"])` in FastAPI gives a duplicate OpenAPI operation-ID warning. Separate `@app.get` and `@app.head` handlers avoid it, and also make it clear that HEAD doesn't count a click.
- 2026-12-09: When writing request bodies with escapes for a repro script, use Python `rb'...'` literals. A normal string turns `\ud800` into a real surrogate, and the client fails before the request reaches the server.
- 2026-12-09: Don't use a Bash heredoc to feed Python that writes `\r\n` inside string literals. The escapes became real newlines and broke the source three times. Use the Edit tool or build the bytes explicitly, for example `b"\x5c"` for a backslash.
- 2026-12-09: The server's tool functions wrap `NotesError` in `ToolError`. Tests that call `list_notes` or `read_note` directly must expect `ToolError`; only `notes.*` helpers raise `NotesError`.
- 2026-12-09: When a test patches `Path.open`, its fake must not call `write_bytes`/`read_bytes` on the same path, because those call `Path.open` and recurse. Call the saved real `open` instead.
- 2026-12-09: The same kind of crash came back a second time: the input check was right, and the error response crashed while repeating the bad input back. When fixing one bad input in the error handler, also test other inputs it might repeat: lone surrogates, `NaN`/`Infinity`, numbers too large for a float.
- 2026-12-09: `pytest -W error::UserWarning` fails during collection here, because Starlette's httpx deprecation warning counts as a `UserWarning`. To catch new warnings, run a small script with `-W always` and filter out that one line.
- 2026-12-09: A catch-all route like `/{code}` (GET or HEAD) also catches fixed paths that have no handler for that method. Probe each fixed path with the catch-all's method (`/health`, `/links`) whenever you add one.
- 2026-12-09: Code that converts timestamps behaves differently by OS: `fromtimestamp` fails on negative values only on Windows. For tests, fake the value through the app's own helper (here `notes.note_stat`) so Linux CI catches it too, rather than relying on `os.utime`.
- 2026-12-09: Make value converters total, so they never raise, and test the extremes (±inf, NaN, ±1e12) as well as the reported value.
- 2026-12-09: To prove a regression test catches the bug, temporarily put the old code back (copy the file aside and restore it) and watch the test fail. Don't use `git stash`: the project is untracked and the stash stack is shared.
- 2026-12-09: Before trusting a reviewer's "this flag is harmless" note, try the cmdlet on a tiny input. `ConvertTo-Json -AsArray` nests an array that is already an array, so the suggested fix that kept `-AsArray` would have left the bug in place.
- 2026-12-09: In PowerShell tests of JSON output, parse with `ConvertFrom-Json -NoEnumerate`. Piping into `ConvertFrom-Json` unrolls the outer array and hides `[[...]]` bugs.
- 2026-12-09: `$x = if (...) {...}` unrolls arrays (0 → `$null`, 1 → a single object); wrap it as `@(if ...)` whenever the result is later used as a collection.
- 2026-12-15: When fixing a text-parsing helper, list every caller's input format first (here: trending-idea text, plain ideas, `repo:` keys, goal titles). A narrow fix can quietly change results for a format nobody mentioned.
- 2026-12-15: For a "skip X" rule in a daily job, write a test that runs the job several times in a row. One run can't show that it moves on and then stops.
- 2026-12-15: When the files are tracked, `git show HEAD:path > path` is a quick way to put the old code back and watch the new tests fail. Save copies of the fixed files first and restore them afterwards.
