PASS

# REVIEW: catch the HTML star-farm wave (spam score, part 2)

Sentinel, 2026-12-19. Reviewed against SPEC.md Part 2 (Part 1 still in force). Reviewed the uncommitted diff in
`factory/scanner.py`, `factory/daemon.py`, `tests/test_scanner.py`, `skills/trending-spam-filter/SKILL.md` and this
folder (`tests/conftest.py`, `tests/test_spam_score.py`, `tests/test_wave.py`, `tests/test_wave_sentinel.py`,
`tests/fixtures/registry_wave.json`, README). No code was changed. This replaces the Part 1 REVIEW.md.

## Gates (re-run for this review)

| Command | Result |
|---|---|
| `python -m ruff check .` (this folder, .venv) | `All checks passed!` |
| `python -m pytest -q` (this folder, .venv) | `119 passed, 1 warning` |
| `python -m unittest discover -s tests` (repo root, system Python) | `Ran 152 tests … OK (skipped=1)` |
| Live smoke: `score_registry` on a temp copy of `D:\factory\registry.json` | 530 rows, 136 flagged (spec says 136). All 14 HTML 133★ rows from 2026-12-18 are flagged. `morluto/rea` 1 `['velocity']`, `GhidraMCP` 0, `Facet` 0, `tear` 0, unchanged. |

## Code against the spec

- `spam_clusters` (`factory/scanner.py:156`): skips empty `created_at`, groups by `(day, language or "")`, sorts by
  `(stars or 0, name)`, starts a new run on `stars*100 > base*(100+2)+100` using integer maths only, and checks
  ≥ 3 rows, ≥ 3 lowercased owners and `base >= 50`. Signature and return type are unchanged. This is the spec's
  algorithm step for step.
- `dup_descriptions` (`:180`): key and length checks are exactly as the spec gives them, and owners are compared
  case-insensitively.
- `spam_check` (`:126`): `dup=False` keyword, rules 13 and 14 exactly as specified (`forks is not None`,
  `stars >= 100`, `forks*100 < stars`, `size_kb < SPAM_TINY_KB`). It stays pure, and slugs are appended in order.
- `score_registry` (`:192`) computes both sets once. Its only callers are `cmd_scan`, `cmd_add`, `cmd_list`,
  `cmd_build` and `daemon.py:381` (Scout). None of them call `spam_check`/`spam_clusters` directly, so no
  caller misses the new `dup` set.
- `merge()` (`:243`): `homepage` is stored as `or ""`. `forks` is set only when `"forks_count" in repo`, so
  `forks_count: 0` is kept (TESTS.md shows a planted bug for this was caught).
- README rules table, fixture list and stale-rows note, plus SKILL.md §1, are updated (Feature 4).
- The diff is small (168 changed lines in scanner.py, 628 insertions and 88 deletions across all 11 tracked files), so the CRLF warnings are not whole-file rewrites.

TESTS.md already covers AC 1–16 with a reference model and a mutation run. I re-ran the gates and the live count
and found nothing that contradicts it.

## Later

- `merge()` `int(repo["forks_count"])` raises on `"forks_count": null`. GitHub always sends an int, so use
  `repo.get("forks_count")` with an `is not None` guard only if another source ever feeds `merge()`.
- `merge()` (Part 1) stores `size_kb=0` when an API object has no `size`. A mock with `forks_count: 0` and ≥ 100★ but
  no `size` would then fire `tiny-no-forks`. Real search results always include `size`. Consider storing `None`
  when `size` is missing.
- Feature 5 / Task 6: **nothing is committed yet.** The ship step must commit Part 1's root files
  (`factory/scanner.py`, `factory/daemon.py`, `tests/test_scanner.py`, `skills/trending-spam-filter/SKILL.md`)
  together with Part 2, including the untracked `tests/fixtures/registry_wave.json`, `tests/test_wave.py` and
  `tests/test_wave_sentinel.py`. Opening the PR is out of scope (`gh` token invalid).
- The `shared-homepage` rule is the next candidate once live rows carry `homepage` (spec Out of scope).
