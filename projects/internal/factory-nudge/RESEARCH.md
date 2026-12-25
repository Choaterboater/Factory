# RESEARCH: factory-nudge

A poller that reads `factory.db` (read-only) and sends one grouped phone alert for each distinct build error that has gone unresolved too long.

## Read first: four facts that differ from the job text

1. **There is no `failed` status.** `builds.status` values in the live DB are `running | pass | fail | error | unshipped`. The schema comment leaves out `unshipped`, but the code writes it (`factory/pipeline.py:33`, `:631`, `:695`). Poll for `fail`, `error` and `unshipped`. A query on `status='failed'` matches nothing, so the poller would never alert.
2. **The MQTT projects the job says to reuse (#22, #33) are not on `main`.** Both builds are themselves `unshipped` behind the same 401: build 9 is `internal/ha-mqtt-button` and build 22 is `internal/bluetooth-battery-report-windows`. Their code exists only in worktrees, so **copy the config shape, don't import it** (details in Recommendation 4).
3. **The daemon detects the 401 earlier than any build does.** At `2026-12-19T00:23:37` it wrote kv `github:auth = {"ok": false, ...}` and an event, "GitHub is signed out…". The first `unshipped` build came **3 h later** at `03:27`. Today the signal reaches only the dashboard banner (`factory/web/app.py:194`), never a phone.
4. **`factory.db` is in WAL mode.** Open it with `sqlite3.connect("file:<path>?mode=ro", uri=True)`. **Don't** use `immutable=1`: it skips the `-wal` file and returns stale rows while the daemon is running.

## Who wants this and why

- **The operator** (customer: internal). Measured from `factory.db` on 2026-12-25:
  - 19 builds sit at `unshipped`, all with one error: `pr create failed: HTTP 401: Requires authentication … Try authenticating with: gh auth login`.
  - The first one finished 2026-12-19 03:27 and the last 2026-12-25 13:42. That is **6 days and 19 builds**, and nobody was told.
  - Taking the latest build for each `key`: 18 `unshipped`, 3 `pass`, 1 `running`.
- **The other agents.** Atlas, Herald and Scout have each found this 401 separately in daily runs (see Scout MEMORY 2026-12-22, and the `ship-gap-audit` skill). One alert would have saved those runs.
- **What it would have changed this week:**
  - Polling builds with a 30-minute threshold: alert at about 2026-12-19 04:00, after 1 unshipped build instead of 19.
  - Also polling kv `github:auth`: alert at about 00:53 on 2026-12-19, before any build was lost.
- **Why existing pieces don't cover it:**
  - The daemon's `check_github` (`factory/daemon.py:246`) only writes `events` and kv.
  - `factory-status-light` shows only "last build failed", as one red LED, on a board that has never been flashed.
  - Neither one leaves the PC, and neither says *what* to do.

## Research coverage

`research/` is **empty again**. `SOURCES.md` shows 0 items from HN, GitHub and Stack Overflow, and Reddit and Bluesky returned 403. The topic line `python poller reads factory db without` is generic: the query builder dropped the key nouns (ntfy, alert, dedup). Instead:

- I measured the local DB and code (above).
- I ran two targeted web searches (ntfy publish API; Alertmanager grouping and repeat).
- Competitor notes not linked below come from general knowledge and are marked that way.

## Top pain points and feature requests

| # | Pain / request | Evidence |
|---|---|---|
| 1 | One root cause becomes N failures, and nobody notices for days | Local: 19 rows with an identical `error`, over 6 days (`builds` table) |
| 2 | Alert storms: one message per failure trains you to ignore them | Alertmanager is built around `group_by` plus `group_interval` and `repeat_interval` for exactly this reason ([Prometheus config](https://prometheus.io/docs/alerting/latest/configuration/), [Grafana grouping](https://grafana.com/docs/plugins/grafana-prometheusalerting-app/latest/fundamentals/notifications/group-alert-notifications/)) |
| 3 | Repeat timing confuses people: "why did it re-send / not re-send?" | Many threads on this: [repeat_interval not working](https://groups.google.com/g/prometheus-users/c/MTywFq3l00Y), [sends every 4 h even if repeat is longer](https://groups.google.com/g/prometheus-users/c/n_RD-vywEcQ), [actual repeat = group + repeat?](https://groups.google.com/g/prometheus-users/c/9fLmBD2Sdts/m/aFj_fPkeAwAJ). Lesson: keep the re-alert rule simple and visible in the state file. |
| 4 | Alerts that say *what broke* but not *what to do* | The job's example ends in "run gh auth login", and the error text already holds that hint (`Try authenticating with: gh auth login`) |
| 5 | Getting to the phone with no cloud account | ntfy is plain HTTP POST, with `Title`, `Priority` (1–5) and `Tags` headers ([ntfy publish docs](https://docs.ntfy.sh/publish), [third-party summary](https://redjax.github.io/redkb/utilities/ntfy/index.html)) |
| 6 | Update one notification in place instead of stacking new ones | ntfy sequence ID / `X-Sequence-ID` is described by [Home Assistant's ntfy action](https://www.home-assistant.io/actions/ntfy.publish/) and a [connector page](https://www.withone.ai/knowledge/ntfy/conn_mod_def%3A%3AGNzUC8Dar4w%3A%3Atah3wZJsSoe5MOiqtsBtvA). **Not confirmed in the official docs excerpt I saw.** Optional only; check docs.ntfy.sh before using it. |

## Existing tools people use or compare

| Tool | Key features | Weakness for this job |
|---|---|---|
| **Prometheus Alertmanager** ([docs](https://prometheus.io/docs/alerting/latest/configuration/)) | `group_by`, dedup by labels, `repeat_interval` (default 4h), resolved notices | Needs Prometheus and a metrics exporter for `factory.db`. Heavy for one SQLite file, and its repeat semantics confuse people (see links above). **Take the ideas:** group by key, send a resolved notice, keep repeats simple. |
| **ntfy** ([publish docs](https://docs.ntfy.sh/publish)) | One HTTP POST reaches the Android/iOS app; priority, tags, optional auth token; self-hostable | It's a transport, not a monitor: no grouping or state. **Use it as the default publisher.** |
| **Home Assistant + MQTT** (our #22/#33 style) | The broker is already on the LAN; HA automations can push to the phone app | Two hops (MQTT → HA automation → phone), so the operator has to write an HA automation. Good as a second publisher, not the only one. |
| **Healthchecks.io / Uptime Kuma** (general knowledge) | Dead-man's-switch pings and HTTP/port checks, with many notifiers | They watch "did the job run / is the service up". They can't read *why* builds are stuck or group them by error text. |
| **Apprise** (general knowledge) | One library, about 100 notification targets | A large dependency for 2 targets. Note it as an upgrade path, not for the MVP. |
| **In-repo: daemon `check_github` + dashboard banner** | Already knows about the 401 within 10 min (`GITHUB_CHECK_SECS = 600`) | Only on the dashboard, never sent out. **The nudge should read its kv output, not repeat the `gh auth status` call.** |
| **In-repo: `factory-status-light`** | Physical LED for `failed=1`, `daemon=0` | Hardware not flashed; no error text, no count, not on the phone. |

## Recommendations (what we must build to be worth using)

1. **Query the real statuses on the latest build per key, and age by `finished_at`.**
   - Select `status IN ('fail','error','unshipped')` and keep a row only if it is the newest `id` for its `key`. A key retried later to `pass` must not alert.
   - "Stuck for longer than T" means `now - finished_at > T` (ISO-8601 with `+00:00`, so parse with `datetime.fromisoformat`). The default T is 30 min.
   - Group with `status` as part of the group key, so "19 builds unshipped" and "1 build failed" never merge.
   - Test with the live DB's error strings, including the embedded `\n` in the 401 text.
2. **Use a fixed, readable fingerprint for each error, and add a fix hint.**
   - Fingerprint = `status` + the error's first line, with whitespace collapsed and URLs/digits kept, so "HTTP 401" stays distinguishable.
   - Keep a small ordered hint table, first match wins:
     - `HTTP 401` or `gh auth login` → "run `gh auth login`"
     - `interrupted: the factory service stopped` → "restart the factory daemon"
     - `checks still failing` → "open the build's REVIEW/FIXES"
   - Message format: `19 builds unshipped for 6d: pr create failed: HTTP 401 — run gh auth login`, with up to about 5 build keys listed in the body.
3. **Keep the state file small and write it atomically, with a predictable re-alert rule.**
   - Store JSON `{fingerprint: {count, keys, first_seen, last_sent}}`, written to a temp file and moved into place with `os.replace`.
   - Send when a fingerprint is **new**, when its **count changes**, or (optional) after a long `remind_after`, default 24h.
   - Send one **resolved** notice when a fingerprint disappears.
   - **Update state only after a publish succeeds**, so a broker outage retries on the next poll.
   - A missing or corrupt state file means "empty, log a warning", not a crash.
   - Add a minimum gap between sends per fingerprint (e.g. 1h, still sending at least once). This week the count changed 19 times; without the gap the phone would have buzzed 19 times.
4. **Use two publishers behind one interface, with ntfy as the default and stdlib only.**
   - `Publisher.publish(title, body, priority, tags) -> None`, raising on failure. Tests use a `FakePublisher` that records calls.
   - **ntfy:** `urllib.request` POST to `<server>/<topic>` with `Title`, `Priority`, `Tags` headers. Optional token from `NUDGE_NTFY_TOKEN`, never stored in the config file.
   - **MQTT:** copy the shape of btbattery's `[mqtt]` section: `host`, `port` (default 1883), `username`, `client_id`, `tls`, with the password **only** from an env var (`NUDGE_MQTT_PASSWORD`), and reject a `password` key in the TOML, as `btbattery/config.py:78` does. The ESP32 project's default broker is `mqtt://homeassistant.local:1883`.
   - Make `paho-mqtt` an **optional extra** imported lazily (2.1.0 is installed locally), so CI and tests run without it.
   - Use a fixed MQTT topic, e.g. `factory/nudge/<fingerprint-hash>`, JSON payload, `retain=False`.
5. **Watch kv `github:auth` as a second signal; it is the 3-hours-earlier alert.**
   - When `ok` is false for longer than T, raise a fingerprint `github-auth` → "GitHub signed out: run `gh auth login`".
   - When the `github:auth` alert and the 401 `unshipped` group are both active, send them as one alert.
   - Optional and cheap: a stale `daemon:heartbeat` (over 10 min) alert, because nothing else reports a dead daemon off-PC.
6. **Prove it is read-only, test it with temp SQLite, and match project CI.**
   - Per-project CI runs Python **3.12**, `pip install -e ".[dev]"`, `ruff check .` and `pytest -q` (from `.github/workflows/internal-notes-mcp.yml`). The build should add `.github/workflows/internal-factory-nudge.yml` in the same form, and stay 3.12-compatible (local is 3.14).
   - Tests should create a temp DB with the real `builds` and `kv` DDL, copied from `factory.db`, with `journal_mode=WAL`.
   - Cover these cases:
     - grouping (19 identical rows → 1 alert)
     - status split
     - latest-per-key
     - threshold edge
     - no repeat on unchanged state
     - re-alert on count change
     - resolved notice
     - publish failure leaves state unchanged
     - corrupt state file
     - the DB file's hash is unchanged after a poll
     - a write through the poller's connection raises `sqlite3.OperationalError`
   - The CLI needs `--once`, `--dry-run` (print the alerts, publish nothing) and `--interval N`.

## Scope guardrails for the planner

- Don't modify `factory/` (the daemon or pipeline). This is a standalone project under `projects/internal/factory-nudge/`, and it reads the DB through `--db` (default `D:/factory/factory.db`, or the `FACTORY_DB` env var).
- Don't call `gh` or GitHub. The daemon already does that, and the nudge only reads its result.
- This project will ship as `unshipped` too until `gh auth login` is run. That's expected; it is the alert it exists to send.
