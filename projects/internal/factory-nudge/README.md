# factory-nudge

A small poller that opens `factory.db` **read-only** every few minutes. It finds builds whose
latest row has been `fail`, `error` or `unshipped` for longer than a threshold and sends **one**
phone alert per `(status, first error line)`, for example:

```
18 builds unshipped
pr create failed: HTTP 401: Requires authentication (https://api.github.com/graphql)
Fix: run gh auth login
Oldest: 6d ago
Keys: internal/add-factory-sync-merge, ... (+13 more)
```

It also watches two daemon signals in `kv`: `github:auth` ("GitHub signed out", which fires hours
before the first build is lost) and `daemon:heartbeat` ("Factory daemon silent").

A state file stops repeats. A group alerts again only when its count changes (at most once per
`min_gap_min`) or after `remind_after_h`. When a group clears, one `Resolved: …` notice goes out.

Alerts go to [ntfy](https://ntfy.sh) (the default) or to an MQTT broker. The runtime uses the
standard library only. MQTT needs the optional `paho-mqtt` extra.

## Install

Python 3.12 or newer (`requires-python = ">=3.12"`; everything below was run locally on Python
3.14.0, and CI runs 3.12). From `projects/internal/factory-nudge/`, ideally in a venv
(`python -m venv .venv` and then `.venv\Scripts\activate`):

```powershell
python -m pip install -e ".[dev]"          # runtime + pytest, ruff, hypothesis
python -m pip install -e ".[dev,mqtt]"     # add paho-mqtt for the MQTT publisher
```

## Run

```powershell
python -m factory_nudge --once --dry-run   # print what would be sent; touches no state file
python -m factory_nudge --once             # one poll, real send (exit 1 if DB unreadable or a send failed)
python -m factory_nudge --interval 5       # poll every 5 minutes until Ctrl-C
factory-nudge --once                       # same, via the console script
```

Other flags: `--db PATH`, `--state PATH`, `--config PATH`, `--threshold MIN`,
`--publisher {ntfy,mqtt}`, `--now ISO` (fixed clock for replays, e.g.
`--now 2026-12-25T14:12:42+00:00`).

## Configure

Copy `nudge.example.toml` to `nudge.toml` in the folder you run from (or pass `--config`):

```toml
[nudge]
db = "D:/factory/factory.db"
threshold_min = 30
min_gap_min = 60
remind_after_h = 24     # 0 turns reminders off
stale_after_min = 15
publisher = "ntfy"

[ntfy]
server = "https://ntfy.sh"
topic = "a-long-random-topic-name"

[mqtt]
host = "homeassistant.local"
port = 1883
username = "factory"
client_id = "factory-nudge"
tls = false
topic_prefix = "factory/nudge"
```

Order of precedence: CLI flag, then env var, then TOML, then the default. The DB path defaults to
`D:/factory/factory.db` and the state file to `~/.factory-nudge/state.json`.

Environment variables:

| Variable | Use |
|---|---|
| `FACTORY_DB` | DB path (beaten by `--db`, beats `[nudge].db`) |
| `NUDGE_NTFY_TOKEN` | sent as `Authorization: Bearer <token>` to a protected ntfy topic |
| `NUDGE_MQTT_PASSWORD` | MQTT password (used with `[mqtt].username`) |

Secrets are only read from the environment. A `password` under `[mqtt]` or a `token` under
`[ntfy]` is a config error (exit 2), as is `publisher = "ntfy"` without a topic (outside
`--dry-run`) or `publisher = "mqtt"` without `paho-mqtt` installed.

## Get the alerts on your phone (ntfy)

1. Install the ntfy app (Android: Play Store / F-Droid, iOS: App Store).
2. Tap **+**, enter the same topic as `[ntfy].topic` (server `https://ntfy.sh` unless you host
   your own) and subscribe. Anyone who knows the topic name can read it, so use a long random one
   or a protected topic plus `NUDGE_NTFY_TOKEN`.
3. Run `python -m factory_nudge --once` once to confirm the notification arrives.

MQTT messages go to `<topic_prefix>/<fingerprint>` (QoS 1, not retained) with a JSON payload
`{"body","fingerprint","priority","tags","title"}`, ready for a Home Assistant automation.

## Run it on a schedule (Windows Task Scheduler)

Every 5 minutes, one poll per run (the state file keeps it quiet between runs):

```powershell
schtasks /Create /TN "factory-nudge" /SC MINUTE /MO 5 /TR "\"D:\factory\projects\internal\factory-nudge\.venv\Scripts\python.exe\" -m factory_nudge --once --config D:\factory\projects\internal\factory-nudge\nudge.toml" /F
```

Remove it with `schtasks /Delete /TN "factory-nudge" /F`.

## Test

```powershell
python -m ruff check .
python -m pytest -q
```

Tests build a temporary WAL SQLite DB from `tests/fixtures/schema.sql` + `snapshot.json` (a
read-only copy of the real `builds`/`kv`/`events` rows), use a fake publisher, a local
`http.server` for ntfy and a fake MQTT client. No network is needed. The full run takes about
35 s, most of it the Hypothesis model test.

Three tests, `test_c22_workflow`, `test_c22_no_factory_changes` and `test_c22_readme`, check the
factory repo around this folder (`../../../.github/workflows/internal-factory-nudge.yml` and
`git diff main -- factory`). They pass inside the factory repo and fail if you copy this folder on
its own.

CI: `.github/workflows/internal-factory-nudge.yml` (at the repo root) runs the same install, ruff
and pytest commands on Python 3.12 whenever this folder changes.

## Test and review results

Run again for this release on 2026-12-25, from this folder with Python 3.14.0:

| Command | Result |
|---|---|
| `python -m pip install -e ".[dev]"` (new venv, clean copy of the folder) | exit 0 |
| `python -m ruff check .` | `All checks passed!` |
| `python -m pytest -q` | `99 passed`, 0 skipped |
| `factory-nudge --once --dry-run --db D:/factory/factory.db` (live DB, read-only) | exit 0, two alerts: `18 builds unshipped [0933c83dbdab]` (gh HTTP 401) and `GitHub signed out` |

The 99 tests break down as `test_acceptance.py` 46, `test_rules_cli_dryrun.py` 16,
`test_cli_config.py` 15, `test_poll_state.py` 13, `test_publish.py` 8 and `test_model_state.py` 1
(a Hypothesis state machine).

**TESTS.md (Sentinel): PASS.** Each of the 22 acceptance criteria in SPEC.md has at least one
test in `tests/test_acceptance.py`. The CLI criteria run the real `python -m factory_nudge` in a
subprocess. Two mutations were tried and both were caught: making the min-gap rule always true,
and changing the threshold `<=` to `<`. Not tested yet: the Python 3.12 CI run, which needs the
pushed branch, and real delivery to a phone over ntfy or MQTT, which is a manual check after
merge (see "Get the alerts on your phone").

**REVIEW.md (Sentinel): PASS.** The one must-fix from the first review (ruff failing on
`tests/test_acceptance.py`) was fixed in FIXES.md round 1 without changing any app code.

## Known limitations

These are the review's "Later" items. None of them blocks use.

- **Dry-run on a legacy Windows console.** If a build's `error` text contains characters the
  console code page can't encode (cp1252, for example), `--dry-run` prints a
  `UnicodeEncodeError` traceback (`cli.py:96-103`). Real sends aren't affected. Workaround:
  `$env:PYTHONIOENCODING = "utf-8"` before running, or use Windows Terminal.
- In dry-run, an exception from the publisher isn't caught (`poll.py:367-373`). The stdout
  publisher doesn't raise in practice.
- A non-numeric `[mqtt].port` exits 2 as a config error, but the message is a vague
  `ValueError`.
- The MQTT publisher opens a new connection for every message. That's fine at a few alerts per
  poll.
- The state file is rewritten on every poll, even when nothing changed.

## How it decides

- Only the latest build per `key` counts (highest `id`), so a retried build stops alerting.
- A build is eligible when that latest row is `fail`/`error`/`unshipped`, has `finished_at`, and
  finished more than `threshold_min` ago.
- Fingerprint = `sha1("{status}\n{first error line}")[:12]`, with whitespace collapsed, so the same
  failure keeps the same fingerprint even when later error lines differ.
- The DB is opened with `file:...?mode=ro` (honours the WAL) and closed before each poll returns,
  so the daemon's checkpoints are never blocked.
