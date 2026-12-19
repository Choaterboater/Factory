# Build notes (Shell, 2026-12-18)

Status: every SPEC.md criterion 1–37 is implemented and has tests. Test names are prefixed `test_cNN_`,
so `pytest -q -k c19` runs criterion 19. Gates pass on Windows: install, `ruff check .`,
`compileall -q src`, `pytest -q` (109 tests, about 16 s; most of it is the c11 fuzz run writing 4,000 files).

Decisions where the spec left room:
- **Unknown GGUF tensor type**: one finding per distinct type id. Only truncation against the known
  tensors is checked; gap, overlap, padding and trailing checks are skipped (verdict is `incomplete` anyway).
- **Gaps** (≥ alignment) are reported with the first 16 bytes as evidence; their contents are not
  zero-checked. Padding smaller than the alignment is zero-checked.
- **Trigger rule** recognises `'lit' (not) in X`, `X.startswith/endswith/find/count('lit')` and
  `X ==/!= 'lit'` (either order), where X contains `content`, inside `{% if/elif %}` tags of up to 4,000 characters.
- **`template.command`** runs on normalised text, but offset and evidence are mapped back to the original text.
- **Symlinks** get a `file.symlink` finding in `scan` and are left out of `lock`/`verify`.
- **`scan <file> --lock`** is a usage error (exit 2), because verifying needs a directory.
- **SARIF**: a `region.byteOffset` is set only for file-level findings (no `source`). Template
  offsets are character offsets inside a template, so they go in `properties.offset` instead.
- **`lock` JSON**: every file has a `templates` object (`{}` when it has none).
- Text-mode `overall:` counts every finding, ignored ones included; ignored ones are also counted separately.

Out of scope, as the spec says: the GitHub Action (Sentinel), PyPI publishing, and changes to the CI workflow.
