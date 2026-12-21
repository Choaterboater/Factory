PASS

# TESTS: btbattery, checked against SPEC.md (round 2, after FIXES.md round 1)

Tester: Sentinel, 2026-12-21. Windows 11, Python 3.14, paho-mqtt 2.2.0, winrt 10.0.28000, no broker, AC power.
`btbattery.__file__` resolves to this worktree's `src/`. `PYTHONUTF8` and `PYTHONIOENCODING` were unset for every run.

**Verdict.** The build works and all 21 acceptance criteria pass. The round-1 failure (non-ASCII device
names crash `list`, `list --json` and `--dry-run` when stdout is piped or redirected) is fixed.

**What changed since round 1:** only `src/btbattery/cli.py` and `src/btbattery/publisher.py` (mtime 09:09).
`tests/test_sentinel_acceptance.py` (09:05) is older than the round-1 TESTS.md (09:07), so the fixer did not
edit my tests. The fix: `json.dumps` now uses the default `ensure_ascii=True` in `list --json` and
`DryRunClient.publish`, and `main()` calls `sys.stdout.reconfigure(errors="replace")` for the table.
`ha.dumps` still uses `ensure_ascii=False`, which is fine because paho sends payloads as UTF-8.

## Build

| Gate | Result |
|---|---|
| install `python -m pip install -e ".[dev]"` | PASS (GATES.md) |
| build `python -m ruff check . && python -m compileall -q src` | PASS (`All checks passed!`) |
| test `python -m pytest -q -rs` | PASS: **140 passed, 0 skipped** in 39 s |

## Criteria

| AC | Result | Evidence |
|---|---|---|
| 1 ruff + compileall | PASS | by hand and `test_sentinel_ac1_ruff_and_compileall` |
| 2 pytest exits 0, no unexplained skips | PASS | 140 passed, 0 skipped (`-rs`) |
| 3 `--help` both forms | PASS | both exit 0 and list `list, publish, run` |
| 4 live `list --json` shape | PASS | 3 entries today: `d0491656cd69` MX Master 3S 50, `e99a984fde0b` MX Keys Mac 5, `f46ad7328a72` Xbox 100 (one entry for both devnodes), all `pnp` |
| 5 `-W error::DeprecationWarning` | PASS | `python -W error::DeprecationWarning -m btbattery list --json` exits 0 |
| 6 `address_from_instance_id` | PASS | 3 fact-5 IDs, USB ID → None, case-insensitive |
| 7 `merge_readings` | PASS | Xbox → 1 device 100/pnp; (40, 55, alt 90) → 40/pnp; alt 70 → 70/pnp_alt; 101/None ignored; name fallback |
| 8 unboxing helper | PASS | type 1 → int, None → None, non-integer type → None |
| 9 live reader test | PASS | `test_ac9_live_reader_shape`, `test_sentinel_ac9_live_reader` |
| 10 `ha.py` | PASS | exact topics, every F2 key, connections, `availability_mode`, rename-stable, node sanitising |
| 11 freshness | PASS | online at 4600, offline at 4601; first disconnected poll offline; change while disconnected sets last_seen; vanish → offline |
| 12 heartbeat | PASS | none at 899, publish at 900; any field change publishes at once |
| 13 power interval | PASS | 300 s on battery, 60 s on AC; ACLineStatus 0/1/255 mapping |
| 14 publisher | PASS | LWT before connect, F4 republish order, HA `online` republishes, HA `offline` does nothing, all retained |
| 15 mock-drift guard | PASS | fake and `DryRunClient` methods/params are a subset of paho's; real `Client` built with VERSION2 |
| 16 model-based | PASS | 200 examples × 30 steps, invariants a–e |
| 17 `publish --dry-run` | PASS | status `online`, configs, availability and state per device, all retained, configs before state |
| 18 `run --dry-run --polls 3 --poll-s 1` | PASS | exit 0 in about 2 s, state lines only from poll 1 |
| 19 config | PASS | `password` → 2 naming `BTBATTERY_MQTT_PASSWORD`; `foo` → 2; `poll_s=0` → 2; `--host` overrides; no host → `--host is required` |
| 20 Windows imports isolated | PASS | grep test |
| 21 README | PASS | all required sections present |
| Real-device checks (SPEC section) | SKIPPED | need a broker, Home Assistant and switched-on devices (all showed `connected:false` today) |

## Round-1 defect: re-check

- `pytest -k sentinel_f1`: the 3 regression cases (emoji/CJK name through a pipe for `list --json`, `list`, `publish --dry-run`) pass.
- By hand, with a different script than the regression test (`Ελληνικά Наушники 🎧 テスト`): `list`, `list --json`,
  `publish --dry-run` and `run --dry-run --polls 2` each exit 0 both through `> file` and `| cat`.
- Round trip: `list --json | python json.load` and the dry-run state payload both give back the exact original name.

## Notes (they don't fail the build; carried over from REVIEW.md "Later")

1. `list` takes about 5.3 s because the paired-AEP query hits its 5 s cap on this PC. `connected` then relies on the devnode flag, unproven until a device is switched on.
2. `run --poll-s` sets only the AC interval. On battery power AC18's command would sleep 300 s. Passes here (AC power).
3. The table output replaces unencodable characters with `?` when redirected. That is acceptable for a human-readable table; `--json` is lossless.
