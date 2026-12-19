# Bolt memory

## Pinned

## Lessons
- 2026-12-09: Never stop processes by port or by name, like I did with port 8765 here. Pick a free random port first, start the server so you get its process ID, and stop only that ID in a `finally` block.
- 2026-12-09: In PowerShell, don't pass a JSON body to `curl.exe` inline because the quotes get mangled. Write it to a temp file and send it with `--data-binary @file`.
- 2026-12-09: For FastAPI on SQLite, an app factory that opens the database at startup works well. Importing the module touches no files, and each test can build an app on its own temporary database.
