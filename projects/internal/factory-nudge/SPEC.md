# SPEC: factory-nudge

**Owner of this spec:** Atlas · **Builder:** next pipeline step · **Customer:** internal (the operator)

## What it is

`factory-nudge` is a small Python poller that opens `factory.db` **read-only** every N minutes. It finds builds that have been stuck at `fail`, `error` or `unshipped` for longer than a threshold and groups them by status and error. It sends **one** phone alert per group, for example "18 builds unshipped … Fix: run gh auth login", through ntfy (the default) or MQTT. It also watches two daemon signals that already exist in `kv`. `github:auth` is the "GitHub signed out" check, and it fires about 3 hours before the first build is lost. `daemon:heartbeat` covers a daemon that has gone silent. A state file stops repeats: a group alerts again only when its count changes (rate-limited) or after a long reminder interval, and it sends one "Resolved" notice when the group clears. It is for the operator, who this week went 6 days and 19 builds without being told that `gh` was logged out.

## Facts the builder must not re-derive (checked by Atlas on 2026-12-25)

- **There is no `failed` status.** The real values are `running | pass | fail | error | unshipped` (`factory/pipeline.py:33`, `:631`, `:695`). Alert on `fail`, `error` and `unshipped`.
- **Only the latest build per `key` counts** (max `id`). In the snapshot, `internal/spam-filter-into-scanner` has two `unshipped` rows (ids 14 and 16), so the 401 group is **18**, not 19. `notes-mcp` (`fail`) and `nes-cart-jukebox` (`error`) were later retried, so neither alerts.
- **`factory.db` is in WAL mode.** Open it with `sqlite3.connect(f"file:{path}?mode=ro", uri=True)`. Never use `immutable=1`, because it skips the `-wal` file.
- **The `kv` values are JSON text.** `github:auth` = `{"ok": false, "detail": "...", "checked": "<iso>"}`. `daemon:heartbeat` = `"<iso>"` (a JSON string). The daemon writes the heartbeat every 15 s tick (`factory/daemon.py:49`).
- **The signed-out start time is in `events`, not `kv`.** On every switch to ok=false, `check_github` writes an event whose `message` starts with `GitHub is signed out` (`factory/daemon.py:214`), and on the switch back one that starts with `GitHub is signed in again`.
- The #22/#33 MQTT projects are **not on `main`**. Copy the `[mqtt]` config *shape* (host, port, username, client_id, tls, password only from an env var), and don't import anything from them.
- All timestamps are ISO-8601 with `+00:00`. Parse them with `datetime.fromisoformat`.

## Fixtures (already in the folder, don't regenerate)

| File | sha256 | Contents |
|---|---|---|
| `tests/fixtures/schema.sql` | `eb4fb53bc1a5de0ae7481f4a6cd6c9f7c00bebae240068d8be79926daa3a3201` | Real DDL for `builds`, `kv` and `events`, copied from `factory.db` |
| `tests/fixtures/snapshot.json` | `f2b907cc39b9ebd65ea3a7fc0d08a6d3e4cc516530a46ec04cc003efe2c9db48` | `builds` ids 1–26 (`id,key,status,error,started_at,finished_at`), kv `github:auth` and `daemon:heartbeat`, and event 232 |

Tests build a temp SQLite DB from these: run `schema.sql`, insert the rows, set `PRAGMA journal_mode=WAL`. Add a helper `tests/conftest.py::make_db(tmp_path, builds=None, kv=None, events=None)` that defaults to the snapshot. Extra synthetic rows for other cases go through the same helper.

## Stack and how it runs

- Python **≥3.12** (CI uses 3.12, local is 3.14). Use **stdlib only at runtime**: `sqlite3`, `tomllib`, `urllib.request`, `json`, `argparse`, `hashlib`.
- `paho-mqtt>=2` goes in the optional extra `[mqtt]` and is imported **lazily**, only when the MQTT publisher is built. `[dev]` = `pytest`, `ruff`, `hypothesis`.
- Package: `src/factory_nudge/`. Entry points: `python -m factory_nudge` and the console script `factory-nudge`.
- Commands (run in this folder):
  - Install: `python -m pip install -e ".[dev]"`
  - Lint: `python -m ruff check .`
  - Test: `python -m pytest -q`
  - Run once with no sending: `python -m factory_nudge --once --dry-run`
  - Run continuously: `python -m factory_nudge --interval 5`

Suggested modules (the builder may merge them): `db.py` (read-only queries), `rules.py` (grouping, fingerprints, hints, message text), `state.py`, `publish.py`, `config.py`, `cli.py`.

## Features

### F1: Read-only reader
- Opens with `mode=ro` URI, runs its queries, and **closes the connection before the poll returns**. A long-lived reader would block the daemon's WAL checkpoints.
- Reads:
  - the latest row per `key` from `builds`
  - kv `github:auth` and `daemon:heartbeat`
  - the newest `events` row whose `message` starts with `GitHub is signed out`, plus whether a later row starts with `GitHub is signed in again`
- DB path, highest priority first: `--db`, env `FACTORY_DB`, config `[nudge].db`, then `D:/factory/factory.db`.

### F2: Grouping, fingerprints, hints and message text
- **Eligible build:** the latest row for its key, `status in ('fail','error','unshipped')`, `finished_at` not null, and `now - finished_at > threshold` (**strictly greater**; default threshold 30 min).
- **Group key:** `(status, first_line)`.
  - `first_line` = the first line of `error` (`splitlines()[0]`) with whitespace runs collapsed to one space and the ends stripped. An empty error becomes `(no error text)`.
  - **Fingerprint** = `sha1(f"{status}\n{first_line}".encode()).hexdigest()[:12]`.
- **Hint table**, matched as substrings against the **full** `error` (the 401's `gh auth login` is on line 2). First match wins:
  1. `HTTP 401` or `gh auth login` → `run gh auth login`
  2. `interrupted: the factory service stopped` → `restart the factory daemon`
  3. `checks still failing` → `open the build's REVIEW.md / FIXES.md`
- **Group message:**
  - Title: `f"{n} build{'s' if n != 1 else ''} {status}"`
  - Body lines, joined with `\n`:
    1. `first_line`
    2. `Fix: <hint>`, only if a hint matched
    3. `Oldest: <age> ago`, where age is measured from the group's earliest `finished_at`
    4. `Keys: ` followed by the first 5 keys in sorted order joined by `, `, then ` (+K more)` when n > 5
- **Age format:** floor of the largest unit. `s >= 86400` gives `{d}d`, `s >= 3600` gives `{h}h`, otherwise `{m}m`.
- **Alert order** in one poll: build groups sorted by `(status, first_line)`, then `github-auth`, then `daemon-stale`.

### F3: Daemon signals from `kv`
- **`github-auth`** (fingerprint is the literal `github-auth`).
  - Active when `github:auth.ok` is false and `now - since > threshold`.
  - `since` = the `ts` of the newest `GitHub is signed out…` event that has no later `GitHub is signed in again…` event. If no such event exists, use `github:auth.checked`.
  - Title: `GitHub signed out`
  - Body: `{detail}\nFix: run gh auth login\nSince: {age} ago`
- **`daemon-stale`** (fingerprint is the literal `daemon-stale`).
  - Active when `now - heartbeat > stale_after` (strictly greater; default 15 min).
  - A missing key means not active. A heartbeat in the future means not stale.
  - Title: `Factory daemon silent`
  - Body: `Last heartbeat: {age} ago\nFix: restart the factory daemon`
- Both signals have `count = 1` for the re-alert rule.

### F4: State file and re-alert rule
- **Format:** JSON `{"version": 1, "alerts": {fingerprint: {"title", "count", "keys", "first_sent", "last_sent"}}}`.
  - Write it atomically (temp file in the same folder, then `os.replace`).
  - Default path: `~/.factory-nudge/state.json`, overridden by `--state` or `[nudge].state`. Create the folder if it's missing.
  - A missing file means empty state. An unreadable or invalid file also means empty state, with **one warning line on stderr**. Never crash on it.
- **Per poll, for each active fingerprint F** (count n):
  - **F not in state:** send. On success, store it with `first_sent = last_sent = now`.
  - **In state, n == stored count:** send only if `remind_after > 0` and `now - last_sent >= remind_after` (default 24 h). On success set `last_sent = now`.
  - **In state, n != stored count:** send only if `now - last_sent >= min_gap` (default 60 min). On success store the new count, keys, title and `last_sent = now`. If the gap hasn't passed, **leave the entry unchanged**, so a later poll after the gap still sees the difference and sends.
- **Every fingerprint in state that isn't active:** send a resolved notice. On success, delete the entry.
  - Resolved title: `f"Resolved: {stored title}"`
  - Resolved body: `No longer seen.`
- **Publish failure** (the publisher raises): that fingerprint's entry stays exactly as it was (not created, updated or deleted). The other fingerprints are still processed, and the poll reports the failure.
- **Hand check of the gap rule** (min_gap 60 m):

  | Time | Count | What happens |
  |---|---|---|
  | t0 | 1 | sent ("1 build"), state count 1 |
  | t0+10m | 2 | not sent (gap), state still 1 |
  | t0+59m | 3 | not sent |
  | t0+60m | 3 | sent ("3 builds"), state 3 |
  | t0+70m | 3 | not sent (same count, reminder not due) |

### F5: Publishers
- **Interface:** `publish(fingerprint: str, title: str, body: str, priority: int, tags: list[str]) -> None`. It raises on failure.
  - Alerts use priority 4 and tags `["warning"]`.
  - Resolved notices use priority 2 and tags `["white_check_mark"]`.
- **`NtfyPublisher`:**
  - `POST {server}/{topic}` with `urllib.request` and a 10 s timeout.
  - Body: UTF-8 `body`.
  - Headers:
    - `Title`, encoded to ASCII with `errors="replace"`
    - `Priority` (a str)
    - `Tags`, comma-joined
  - If env `NUDGE_NTFY_TOKEN` is set, also send `Authorization: Bearer <token>`.
  - Any non-2xx response or URL error raises.
- **`MqttPublisher`:**
  - Topic `f"{topic_prefix}/{fingerprint}"` (default prefix `factory/nudge`).
  - Payload `json.dumps({"fingerprint","title","body","priority","tags"}, sort_keys=True, separators=(",", ":"))`.
  - QoS 1, `retain=False`.
  - Takes `client_factory` (default builds a paho 2.x client), so tests inject a fake.
  - Password only from env `NUDGE_MQTT_PASSWORD`.
- **`StdoutPublisher`** (used by `--dry-run`): writes `f"== {title} [{fingerprint}] ==\n{body}\n\n"` to stdout.

### F6: CLI, config and loop
- **Flags:**
  - `--db`, `--state`, `--config` (TOML, default `./nudge.toml` if present)
  - `--once`, `--dry-run`
  - `--interval MIN` (default 5)
  - `--threshold MIN`
  - `--publisher {ntfy,mqtt}`
  - `--now ISO`: overrides the clock; for tests and replay
- **TOML sections:**
  - `[nudge]`: `db`, `state`, `interval_min`, `threshold_min` (30), `min_gap_min` (60), `remind_after_h` (24; 0 turns it off), `stale_after_min` (15), `publisher` ("ntfy")
  - `[ntfy]`: `server` (default `https://ntfy.sh`), `topic`
  - `[mqtt]`: `host`, `port` (1883), `username`, `client_id` ("factory-nudge"), `tls` (false), `topic_prefix`
  - CLI beats env, env beats TOML, TOML beats defaults.
- **Config errors exit with code 2 and a one-line message on stderr.** They are:
  - a `password` key under `[mqtt]` or a `token` key under `[ntfy]` (secrets come only from env)
  - `publisher = "ntfy"` with no topic, outside `--dry-run`
  - `publisher = "mqtt"` while paho isn't installed
- **`--dry-run`:** uses `StdoutPublisher`, and does **not read or write** the state file. Every active alert is printed, which shows what would go out from a clean state.
- **`--once`:** one poll. Exit 0 if it finished, even when alerts were sent. Exit 1 if the DB couldn't be read or any publish failed.
- **Loop (no `--once`):**
  - poll, then sleep `interval` minutes, and repeat
  - a poll error prints one stderr line and the loop continues
  - Ctrl-C exits 0
  - Build it as `run_loop(poll, sleep, max_polls=None)` so tests drive it without real sleeping.
- **CI and docs:**
  - Add `.github/workflows/internal-factory-nudge.yml` (at the **repo root**), copied from `internal-notes-mcp.yml`, with the paths and working-directory changed to `projects/internal/factory-nudge`.
  - Write `README.md`: install, `nudge.toml` example, how to subscribe to the ntfy topic on a phone, a Windows Task Scheduler line, and the env vars.

## Acceptance criteria

All are checked with `python -m pip install -e ".[dev]"`, then `python -m pytest -q` / `python -m ruff check .` / the CLI lines given, run from `projects/internal/factory-nudge/`. "Snapshot DB" means a temp DB built from the fixtures. No network access beyond `127.0.0.1` is needed.

1. `python -m ruff check .` exits 0, and `python -m pytest -q` exits 0 with no tests skipped. `sha256` of both fixture files still matches the table above.
2. `python -c "import factory_nudge, sys; from factory_nudge import cli; assert 'paho' not in sys.modules"` exits 0. Importing and running the ntfy and dry-run paths never imports paho.
3. **Dry-run on the snapshot at 14:12:42.** Build a snapshot DB at `<tmp>/f.db`, then run `python -m factory_nudge --db <tmp>/f.db --state <tmp>/s.json --once --dry-run --now 2026-12-25T14:12:42+00:00`. It exits 0, `<tmp>/s.json` does not exist afterwards, and stdout is **exactly**:
   ```
   == 18 builds unshipped [0933c83dbdab] ==
   pr create failed: HTTP 401: Requires authentication (https://api.github.com/graphql)
   Fix: run gh auth login
   Oldest: 6d ago
   Keys: internal/add-factory-sync-merge, internal/bluetooth-battery-report-windows, internal/factory-ship-audit, internal/factory-ship-root-code, internal/factory-status-light (+13 more)

   == GitHub signed out [github-auth] ==
   - The token in default is invalid.
   Fix: run gh auth login
   Since: 6d ago

   ```
   This is a pytest test that runs the CLI through `subprocess` or `cli.main([...])` with captured stdout. Both blocks end with a blank line.
4. **Threshold edges on the snapshot, dry-run.**
   - `--now 2026-12-19T00:53:37+00:00` prints nothing (exactly 30 min since the event).
   - `--now 2026-12-19T00:53:38+00:00` prints only the `GitHub signed out [github-auth]` block, with `Since: 30m ago`, and no build group (the first unshipped finished at 03:27:55).
   - `--now 2026-12-19T03:57:55+00:00` prints no build group.
   - `--now 2026-12-19T03:57:56+00:00` prints `== 1 build unshipped [0933c83dbdab] ==` with `Keys: internal/nes-pad-usb`.
5. **Heartbeat edges on the snapshot** (heartbeat `2026-12-25T14:05:02+00:00`).
   - `--now 2026-12-25T14:20:02+00:00` has no `daemon-stale` block.
   - `--now 2026-12-25T14:20:03+00:00` ends with:
     ```
     == Factory daemon silent [daemon-stale] ==
     Last heartbeat: 15m ago
     Fix: restart the factory daemon

     ```
   - With the `daemon:heartbeat` row removed, there is no `daemon-stale` block at any time.
6. **Latest-per-key.**
   - On the snapshot there is no `fail` or `error` group at any `--now`, because ids 2 and 6 were retried to `pass`.
   - Inserting a `pass` row (id 27) for `internal/registry-audit` changes the 401 group to `17 builds unshipped` at 14:12:42.
   - A `running` row (null `finished_at`) for a key hides that key's older `unshipped` row.
7. **Status split and hints.** Add synthetic latest rows: one `fail` "checks still failing after 3 fix round(s)", one `error` "interrupted: the factory service stopped", and one `error` with an empty error. The result is separate groups `1 build error` (two of them: one with `Fix: restart the factory daemon`, one whose first body line is `(no error text)` and has no `Fix:` line) and `1 build fail` with `Fix: open the build's REVIEW.md / FIXES.md`. An `unshipped` row with the same error text as a `fail` row never joins the `fail` group.
8. **Fingerprints are stable.** Two errors that differ only in whitespace or in line 2+ get the same fingerprint. `HTTP 401` and `HTTP 403` first lines get different ones. The snapshot 401 group's fingerprint is `0933c83dbdab`.
9. **Read-only proof.** A pytest test keeps a writer connection open on the snapshot DB (as the daemon would), then runs one non-dry poll with a fake publisher. Afterwards:
   - the main DB file's sha256 is unchanged
   - the `builds`, `kv` and `events` row counts are unchanged
   - `db.connect_ro(path).execute("INSERT INTO kv VALUES ('x','1','t')")` raises `sqlite3.OperationalError`
   - after the writer is closed, `os.remove(<db>)` succeeds, which proves the poller closed its connection (meaningful on Windows)
10. **No repeat.** On the snapshot **with the `daemon:heartbeat` row removed** (otherwise a day-later poll also raises `daemon-stale`), with a `FakePublisher` and a real temp state file:
    - poll at 14:12:42 sends 2 messages
    - poll again at 14:17:42 sends 0
    - poll again at 2026-12-26T14:12:42 sends 2 reminders (`remind_after` 24 h)
    - with `remind_after_h = 0`, that last poll sends 0
11. **Count change and gap.** Reproduce the F4 hand-check table with a synthetic group, using `FakePublisher` and min_gap 60 m: sends at t0 and t0+60m only, with titles `1 build unshipped` and `3 builds unshipped`. The state file shows `count: 3` after t0+60m.
12. **Error change and resolve.** Start with a state where the 401 group was sent. Then make the latest rows' error a different text. The next poll sends the new group's alert **and** `Resolved: 18 builds unshipped` with body `No longer seen.`, priority 2, tags `["white_check_mark"]`, and the old fingerprint is gone from the state file. When `github:auth.ok` turns true, one `Resolved: GitHub signed out` is sent.
13. **Publish failure.** A `FakePublisher` raises for one fingerprint and succeeds for the other.
    - The failed fingerprint is absent from (or unchanged in) the state file, and the other is stored.
    - `--once` exits 1.
    - The next poll, with the publisher healthy, sends the failed one and nothing else.
14. **Corrupt state.** A state file holding `{not json` makes the poll treat state as empty: it sends all active alerts, writes exactly one stderr line containing `state`, and leaves a valid JSON state file. No exception escapes.
15. **Atomic write.** The state file is written through a temp file in the same folder plus `os.replace`. A test patches `os.replace` to raise and asserts the previous state file content is intact.
16. **Model-based state test.** A Hypothesis test (`max_examples >= 300`) runs random sequences of actions against the real poll code with a fake DB layer and a fake clock. The actions are: time advances 1–120 min, a group's count changes, a group appears or clears, and the publisher fails or recovers. After every step it checks:
    - (a) a successful non-first send for a fingerprint whose count changed happens only when ≥ min_gap has passed since its previous send
    - (b) the state's `count` for F equals the count in the last successful publish for F
    - (c) a failed publish leaves state byte-identical for that F
    - (d) no fingerprint is ever sent twice in one poll
17. **ntfy wire format.** A test starts `http.server` on `127.0.0.1:0` in a thread and points `[ntfy].server` at it. One publish then results in one `POST /<topic>` with:
    - body equal to the UTF-8 body
    - headers `Title: 18 builds unshipped`, `Priority: 4`, `Tags: warning`
    - with env `NUDGE_NTFY_TOKEN=abc`, also `Authorization: Bearer abc`

    A server that answers 500 makes `publish` raise.
18. **MQTT wire format.** With an injected fake client, one publish calls `publish("factory/nudge/0933c83dbdab", <payload>, qos=1, retain=False)`. The payload equals `json.dumps({...}, sort_keys=True, separators=(",", ":"))` of the five fields. The password passed to the client comes from `NUDGE_MQTT_PASSWORD`.
19. **Config errors exit 2 with one stderr line:**
    - `[mqtt] password = "x"`
    - `[ntfy] token = "x"`
    - `publisher = "ntfy"` with no topic and no `--dry-run`
    - `publisher = "mqtt"` with `paho` hidden through `monkeypatch.setitem(sys.modules, "paho", None)`
    - Each case has its own test.
20. **Precedence.** `--db` beats `FACTORY_DB`, which beats `[nudge].db`. `--threshold 60` makes `--now 2026-12-19T00:53:38+00:00` print nothing.
21. **Loop.** `run_loop(poll, sleep, max_polls=3)`, with a poll that raises on its 2nd call, calls poll 3 times and sleep 2 times with `interval*60` seconds. It writes one stderr line for the error and returns normally. `KeyboardInterrupt` from `sleep` makes `main()` return 0.
22. **Repo hygiene.**
    - `.github/workflows/internal-factory-nudge.yml` exists. It names `projects/internal/factory-nudge/**` in both `paths:` lists, uses `working-directory: "projects/internal/factory-nudge"` and Python `"3.12"`, and runs the three Install/Lint/Test commands above (a pytest test can parse it as text).
    - `git diff main -- ../../../factory` is empty: no changes to the factory itself.
    - `README.md` documents `NUDGE_NTFY_TOKEN`, `NUDGE_MQTT_PASSWORD`, `FACTORY_DB` and a `schtasks` example.

## Builder task list

1. Write `pyproject.toml` (src layout, `requires-python >=3.12`, extras `dev` and `mqtt`, script `factory-nudge`, ruff target py312) and `src/factory_nudge/__init__.py` / `__main__.py`.
2. `tests/conftest.py`: `make_db()` from `schema.sql` + `snapshot.json` (WAL), plus `FakePublisher` (records calls and can fail per fingerprint).
3. `db.py` (F1), then `rules.py` (F2+F3), as pure functions of `(rows, kv, events, now, settings)`. Get criteria 3–8 green first.
4. `state.py` (F4) and the poll function that ties reader, rules, state and publisher together. Criteria 9–16.
5. `publish.py` (F5). Criteria 17–18.
6. `config.py` + `cli.py` (F6). Criteria 2, 19–21.
7. Workflow file, `README.md`, `nudge.example.toml` (topic placeholder, no secrets). Criterion 22. Run ruff + pytest one last time.

## Out of scope

- Any change to `factory/` (the daemon, pipeline or dashboard), and calling `gh`/GitHub. The nudge only reads what the daemon already wrote.
- Merging the `github-auth` alert and the 401 build group into one message. They stay two fingerprints, which means at most two buzzes for one cause.
- ntfy sequence IDs / editing a notification in place (not confirmed in the official docs), Apprise, email, Slack and Home Assistant automations.
- Running as a Windows service or installer. A Task Scheduler line in the README is enough.
- A real ntfy.sh or MQTT broker round-trip. Tests use a local `http.server` and a fake MQTT client.
- Alerting on `running` builds that hang (no `finished_at`). That needs a separate rule later.

## Check by hand after merge (does not block the build)

- Set a real ntfy topic, run `python -m factory_nudge --once` against the live `D:/factory/factory.db`, and confirm the phone shows "18 builds unshipped" (or the current count) and "GitHub signed out".
- Run `gh auth login`, wait for the daemon to re-ship, and confirm the "Resolved" notices arrive.
