# FIXES: notes-mcp (Patch, 2026-12-09)

Round 1: fixed REVIEW.md findings 1-5. GATES.md and TESTS.md passed. There is no SECURITY.md.
No existing test was weakened or removed. The regression tests are in `tests/test_fixes.py` (12 new tests).

Runs from the project `.venv`:
- `python -m ruff check .` -> `All checks passed!`
- `python -m pytest -q -rs` -> `60 passed`, 0 skipped (the canonical-path test ran on NTFS)

## 1. (Blocking) One unreadable note broke `list_notes`; `read_note` and `note://` gave an unclear error and a traceback

- **Root cause:** `stat()`, `read_bytes()` and `modified_iso()` raised `OSError`, but the tools only caught `NotesError`.
- **Fix in `notes.py`:**
  - New `note_stat(note)`.
  - `read_text` (both the stat and the read) and the new `read_title` turn `OSError` into
    `NotesError("Cannot read note '<path>': <strerror>.")`.
  - `modified_iso` now also accepts an `st_mtime`, so callers can reuse the stat they already did instead of
    calling `stat()` a second time.
- **Fix in `server.py`:**
  - `list_notes`: if a note's `stat()` fails (for example it was deleted after the folder walk), the note is
    skipped. If its content can't be read (for example locked or permission denied), the entry is kept with the
    file-name title. Either way, a warning goes to stderr. Path errors in `subfolder` still return a `ToolError`.
  - `read_note` does the read and the stat inside the `try`, so the client gets a clear `ToolError`.
  - `note_resource` gets a `ResourceError` through `read_text`.
- **Verified for real:** I used `icacls /deny (R)` on a note in a temporary folder.
  - `list_notes` returns both notes.
  - `read_note` returns `is_error` with `Cannot read note 'locked.md': Permission denied.` and no traceback.
  - `search_notes` still skips the locked note.
- **Tests:**
  - `test_list_notes_survives_unreadable_note`
  - `test_list_notes_skips_vanished_note`
  - `test_read_note_unreadable_is_clear_error`
  - `test_read_text_and_stat_raise_notes_error`
  - `test_unreadable_note_over_mcp` (covers list, read, search and the `note://` resource)
  - `test_vanished_note_over_mcp`

## 2. Wrong title and leftover BOM for notes saved with a UTF-8 BOM

- **Fix:**
  - `read_text` decodes with `utf-8-sig` (still `errors="replace"`), and `read_title` opens files the same way.
  - `note_title` also strips a leading `﻿` from each line, in case it is given text that was decoded some
    other way.
- **Effect on AC 7 ("exact file content"):** the BOM is now dropped from `content`. A BOM is an encoding marker,
  not note text, so AC 7 still holds for every file without one (the fixture tests pass unchanged).
- **Test:** `test_bom_title_and_content` (checks the title in `read_note`, `list_notes` and `search_notes`, and
  that the content has no BOM).

## 3. `read_note` returned the path as typed, not the canonical path

- **Fix:**
  - New `_canonical_parts` in `resolve_note` spells each part of the path the way it is stored on disk, using
    directory listings. It first looks for an exact match, then for a single case-insensitive match.
  - It deliberately does not use `resolve()`: that would replace a symlink inside the root with its target,
    while `iter_notes` reports the link's own path.
  - `read_note("SUB/DEEP.MD")` now returns `sub/deep.md`, the same path `list_notes` reports.
- **Tests:** `test_read_note_returns_canonical_path` (skipped on case-sensitive filesystems) and
  `test_read_note_path_unchanged_when_exact`.

## 4. `max_results=True` was accepted as 1

- **Fix:**
  - The `search_notes` parameter is now `Annotated[int, Field(ge=1, le=100, strict=True)]`. The input schema now
    shows `minimum: 1` and `maximum: 100`, and `true` is rejected.
  - `notes.search` also rejects a `bool` or any non-`int` value itself, for callers that skip the schema.
- **Test:** `test_max_results_rejects_bool_and_advertises_range`.

## 5. `list_notes` read every note in full just to get its title

- **Fix:** the new `notes.read_title(note)` reads the file line by line and stops at the first `# ` heading.
  - It splits lines with the same `str.splitlines` rules as `note_title`, so both always give the same title.
  - `list_notes` also uses one `stat()` for both `size_bytes` and `modified`.
- **Tests:**
  - `test_list_notes_title_reads_only_head`: a 900 KB note is listed with `read_bytes` patched to fail.
  - `test_read_title_matches_note_title`: compares the two on headings further down the file, CRLF line endings,
    `#nospace`, an empty `# ` and a ` ` line separator.

## 6. AC 19 (green CI on the PR): not a code issue, so I didn't change anything

The workflow file is still untracked, and `gh` is not authenticated on this machine. Opening the PR and confirming
its CI run belongs to Herald (release/PR) and Sentinel (CI check).

# Round 2 (Patch, 2026-12-09): fixes for TESTS.md / REVIEW.md round 2

Result: `python -m pytest -q`: **77 passed**, 0 skipped (Windows 11, temp on C:, so the 8.3 tests ran).
`ruff check .` and `compileall -q src` pass. No existing test was changed or removed.
New tests are in `tests/test_fixes_round2.py`.

## 1. (Blocking) Hidden notes and folders could be reached through Windows 8.3 short names

- **Cause:** `resolve_note` / `resolve_folder` checked for a leading `.` only on the path the caller typed.
  `_canonical_parts` kept the typed name when the directory listing had no match, so `SECRET~1.MD` (an alias of
  `.secret.md`) and `HIDDEN~1` (an alias of `.hidden`) passed the check, and Windows opened the hidden entry.
- **Fix** (`src/notes_mcp/notes.py`):
  - `_canonical_parts` is now strict. Each part must match a name from `os.listdir` exactly, or match exactly one name
    case-insensitively. Otherwise it raises `Note not found` / `Subfolder not found`. `os.listdir` returns only long
    names, so this also rejects trailing-dot names, `name:stream` (ADS) forms and `sub /x.md`.
  - `resolve_note` canonicalises **before** touching the file, then checks the hidden rule and the Markdown suffix
    again on the canonical parts, and uses the canonical path for the containment and `is_file` checks.
  - `resolve_folder` does the same and builds the folder from the canonical parts.
- **Tests:** `test_hidden_notes_not_readable_via_short_names` (Sentinel's test, now passes),
  `test_short_name_of_hidden_folder_cannot_be_listed`, `test_short_names_refused_over_mcp` (`list_notes(subfolder=
  "HIDDEN~1")`, `read_note` and `note://HIDDEN~1/c.md`), `test_short_name_of_visible_note_not_accepted`,
  `test_windows_name_aliases_refused`, `test_hidden_check_runs_on_canonical_name`.

## 2. `list_notes(subfolder=...)` returned non-canonical paths

- **Fix:** handled by item 1. The folder is now built from the canonical parts, so `list_notes("SUB")` returns
  `sub/b.markdown`, the same as `list_notes()`.
- **Test:** `test_list_subfolder_returns_canonical_paths`.

## 3. Size limit could be exceeded between `stat()` and the read

- **Fix:** `read_text` opens the file and reads at most `limit + 1` bytes, then refuses with the same "1 MB" error if
  it got more than `limit`. The early `stat()` check stays, so a large file is refused without being read.
- **Tests:** `test_note_growing_after_stat_is_refused` (the file grows past 1 MB after `stat()`),
  `test_read_text_reads_at_most_limit_plus_one`.

## 4. Search line numbers drifted on form feeds and Unicode line separators

- **Fix:** the new `notes.split_lines` splits on `\r\n`, `\r` and `\n` only. `search` and `note_title` use it.
  `read_title` iterates the file with universal newlines (the same three breaks) instead of calling
  `str.splitlines()` on each line, so both title functions still agree.
- **Tests:** `test_search_line_numbers_ignore_form_feed_and_unicode_separators`, `test_title_line_rules_match`.
  The existing `test_read_title_matches_note_title` still passes.

## 5. AC 19 (green CI on the PR): still not a code issue

No code change. The workflow file is still untracked, `gh` is unauthenticated, and there is no PR yet. Opening the
PR is Herald's job and confirming its CI run is Sentinel's.

# Round 3 (Patch, 2026-12-09): fixes for REVIEW.md round 3

TESTS.md round 3 passed. REVIEW.md had one blocking item and one pending item. All tests still pass, none were
weakened: **108 passed** on Windows (`pytest -q -W error::SyntaxWarning`), and `ruff check .` and `compileall` pass.

## 1. (Blocking) A note with a pre-1970 or far-future mtime broke `list_notes` and crashed `read_note`

- Reproduced first: on Windows, a note set to `os.utime(..., (-86400, -86400))` made `list_notes()` raise
  `OSError: [Errno 22] Invalid argument` from `datetime.fromtimestamp`.
- Cause: `notes.modified_iso` called `datetime.fromtimestamp(mtime, tz=UTC)`. That raises on Windows for any
  negative time, and on every OS for times past year 9999 (`ValueError`/`OverflowError`) and for NaN.
- Fix (`src/notes_mcp/notes.py`): new `mtime_iso(mtime)` that can't raise. It computes
  `datetime(1970, 1, 1, tzinfo=UTC) + timedelta(seconds=mtime)`, which works for negative values on every OS.
  On `OverflowError` it clamps to `datetime.min`/`datetime.max` in UTC, and on `ValueError`/`TypeError`/`OSError`
  (NaN) it falls back to the epoch. `modified_iso` uses it. Normal timestamps give the same strings as before.
- Regression tests (`tests/test_fixes_round3.py`, 16 cases):
  - `mtime_iso` returns a value `fromisoformat` can parse for -86400, 1e12, -1e12, NaN and ±inf, and exact values
    for typical inputs.
  - `notes.note_stat` is monkeypatched so the failure reproduces on Linux CI too. With those mtimes on one note,
    `list_notes` still returns both notes and `read_note` succeeds, both directly and through `Client`.
  - The reviewer's real-file probe (`os.utime` to -86400) through `Client`. It is skipped if the filesystem refuses
    pre-1970 times.
  - Checked: 16 of these tests fail with the old `fromtimestamp` code, and all pass with the fix.

## 2. AC 19 (green CI on the PR): still pending, not a code issue

No code change. Opening the PR is Herald's job; confirming its CI run is Sentinel's.

# Round 4 (Patch, 2026-12-18): fixes for REVIEW.md round 4/5 and TESTS.md round 5

## 1. Junction loops listed notes repeatedly and two loops hung the server (blocking): fixed

- Cause: `iter_notes` used `os.walk(start)` and only filtered hidden folders. On Windows, `os.walk` follows NTFS
  junctions because `is_symlink()` is False for them. A junction back to the root re-entered the tree on every
  pass, so one loop gave 128 entries for 2 notes, and two loops never finished.
- Fix (`src/notes_mcp/notes.py`):
  - New helper `_real_key(folder)` returns `os.path.normcase(os.path.realpath(folder))`, which resolves both symlinks
    and junctions. If that raises, it falls back to `abspath`.
  - `iter_notes` keeps a `seen` set, seeded with `start`. When pruning `dirnames`, it drops hidden folders, any
    folder whose real path is already in `seen`, and any folder that resolves outside the root. So each real
    folder is entered at most once.
- Tests: `test_acceptance.py::test_one_junction_loop_lists_each_note_once` and
  `::test_two_junction_loops_finish_and_list_each_note_once` now pass. `test_symlink_loop_lists_each_note_once`
  still passes. The new `tests/test_fixes_round4.py::test_folder_reached_twice_is_walked_once` fakes a loop
  through `_real_key`, so Linux CI also guards the logic (the junction tests are skipped there).
- Checked: with the old pruning line put back, `test_one_junction_loop_lists_each_note_once` and
  `test_folder_reached_twice_is_walked_once` fail.

## 2. `resolve_note` trimmed Unicode whitespace (non-blocking): fixed

- `resolve_note` now strips only ASCII whitespace (`" \t\n\r\x0b\x0c"`) instead of calling `str.strip()`. A note
  whose name starts or ends with U+2028 or NBSP can now be read under the path `list_notes` shows. Blank paths that
  contain only ASCII whitespace are still rejected as empty.
- Tests: `test_resolve_note_keeps_unicode_whitespace` fails with the old code and passes now. It is skipped if the
  filesystem refuses the name. `test_resolve_note_still_trims_ascii_whitespace` also passes.

## Runs

- `python -m pytest -q`: 122 passed (119 existing tests + 3 new). `python -m ruff check .`: All checks passed!
- Nothing under `## Later` was changed. AC 19 (CI on a PR) and adding a `windows-latest` CI job are still open.

# Round 5 (Patch, 2026-12-18): fixes for REVIEW.md round 7 and TESTS.md round 6

## 1. An alias (`aaa -> sub`) hid the real folder it points to (blocking): fixed

- **Cause:** the round-4 loop guard in `iter_notes` (`src/notes_mcp/notes.py`) added the real path of
  every kept child folder to `seen`. That included directory symlinks, which `os.walk` never enters, and
  junctions, which it does enter. An alias that sorted first therefore claimed the real folder. With a
  symlink, the real folder's notes disappeared. With a junction, they showed up only under the alias path.
- **Fix:** the walk now never enters an alias. A child folder counts as an alias when its real path is not
  `realpath(parent) + its own name` (compared with `normcase`). This matches how `os.walk` already treats
  directory symlinks, and it rules out loops. `seen` stays as a backstop.
- **Why this differs from the suggested one-liner:** the review suggested
  `key != normcase(abspath(full))`. That marks *every* child as an alias whenever the walk's start path is
  not already a real path. That happens when listing with `subfolder="aaa"` through an alias, and also when
  NOTES_DIR sits under a symlinked or 8.3 short-name temp folder, as on some CI runners. In those cases all
  nested folders would be silently dropped. Comparing against the parent's real path avoids this.
- **Tests:** `test_symlink_alias_does_not_hide_real_folder` and `test_junction_alias_does_not_hide_real_folder`
  now pass, unchanged. I added `test_listing_through_alias_subfolder_keeps_nested_folders`. I confirmed it
  fails with the abspath variant (1 failed) and passes with this fix.

## Runs

- `python -m pytest -q`: 125 passed (124 existing tests + 1 new). `python -m ruff check .`: All checks passed!
- Nothing under `## Later` was changed. AC 19 (CI on a PR) and the `windows-latest` CI job are still open.
