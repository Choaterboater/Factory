PASS

# REVIEW: shortlinks-api, wire hardening (Reviewer: Sentinel, 2026-12-27)

Checked against SPEC.md ("raw-socket HTTP conformance tests and a Host guard"). I did not change any code.

## What I checked

- Gates in the project `.venv`: `ruff check .` printed "All checks passed!", `compileall -q src`
  exited 0, and `pytest -q` gave **326 passed, 5 skipped** in 28 s. `git diff --name-only -- tests/`
  is empty, so no existing test was changed.
- AC 6: the README has `--http httptools` on both run-command lines (14 and 25), and
  `.factory/project.json` `commands.run` has it too.
- `src/shortlinks_api/hostguard.py`, read against the F2 rules:
  - Lines 39–50 handle a bracketed literal. It must parse with `IPv6Address`, and only `:port`
    may follow the `]`.
  - Lines 51–54 handle reg-name/IPv4. The character set is exactly the one in the spec. An empty
    host is valid, and an empty port is invalid.
  - Line 30 checks the port: 1–5 ASCII digits, value ≤ 65535.
  - Line 64 limits the guard to `http` + `1.1`. Line 67 collects every `host` header. Line 68
    lets the request through only when there is exactly one host and it is valid. The 400
    response has the exact body and `connection: close` (lines 71–82). It is pure ASGI and does
    not subclass `BaseHTTPMiddleware`.
  - I tried extra inputs: `[::1]:` → False, `a:+1` → False, `[v1.x]` → False,
    `[::ffff:1.2.3.4]` → True, `:80` → True. The last one is valid because RFC 3986 allows an
    empty reg-name.
- `main.py`: `HTTP_PARSER: Final = "httptools"` is set, and `add_middleware(HostGuardMiddleware)`
  runs in `create_app()`, so TestClient traffic goes through the guard too.
- `tests/test_wire.py`:
  - The vectors (lines 45–75) match every F3 row byte for byte.
  - `SHIPPED_TABLE` and the h11 table match both columns of the spec. Every h11 gap carries an
    RFC comment, and `cl_te` cites §6.3.
  - The `exchange` reader reports `closed` on EOF or reset and stops waiting after a 0.5 s pause
    once a response has arrived, so rows that close don't run into the timeout.
  - The server uses `port=0`, and the docstring credits wirelab as "method only".
- TESTS.md has a Break-it check (wire) section. All five task-7 mutations turned tests red.
  Mutation (b) was green at first, and the builder fixed the test so it now fails. That is an
  honest record and the right fix.
- The tester already covered AC 1–18 on their own (`tests/test_acceptance_wire.py`), so I spent
  my review time on the classification order and the edge values above.

No bugs, crashes or skipped acceptance criteria were found.

## Later

- `is_valid_host(b"[fe80::1%eth0]")` returns True. Python's `IPv6Address` accepts a raw zone
  ID, but RFC 6874 requires `%25` inside a URI. The input is harmless (no `/`, `?` or `@` can get
  through), but a stricter check would reject `%` inside brackets.
- `IPvFuture` literals (`[v1.x]`) are rejected. The spec asks for exactly that, and nobody sends
  them.
- Ports with leading zeros (`a:00080`) are accepted. RFC 3986 allows them.
- `.factory/` is gitignored, so the `commands.run` change in `.factory/project.json` lives only
  in this worktree's local copy and won't be committed with the branch. The factory writes that
  file itself. If the shipped copy has to carry the flag, the factory's project writer needs the
  change too.
- These files are untracked and must be committed by the ship step: `hostguard.py`,
  `tests/test_wire.py`, `tests/test_hostguard.py`, `tests/test_acceptance_wire.py`,
  `RESEARCH.md` and `research/`. None of them is ignored (`git status --short --ignored`).
- The guard sends its 400 without reading the request body. That is fine because uvicorn closes
  on `connection: close`, as the wire tests pin. Worth knowing if the guard is ever reused
  behind a server that doesn't close.
