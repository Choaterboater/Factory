# Agent guide: bluetooth-battery-report-windows (btbattery)

Python CLI/agent for customer `internal`. Python >= 3.11, package `btbattery` (src layout), console
script `btbattery`. Runtime deps: `paho-mqtt`, `winrt-*` (Windows only). Spec: `SPEC.md`.

## Commands (run from this directory)

- Install: `python -m pip install -e ".[dev]"`
- Build/lint: `python -m ruff check . && python -m compileall -q src`
- Test: `python -m pytest -q` (no MQTT broker needed)
- Run: `btbattery --help`, `btbattery list --json`, `btbattery publish --dry-run`

## Layout and rules

- Only `reader_winrt.py` imports `winrt`, and only `power.py` uses `ctypes.windll`
  (`tests/test_cli.py` enforces this).
- `parse.py`, `state.py` and `ha.py` are pure. Time is always an injected `now()` returning int seconds.
- `publisher.Publisher` works with any paho-compatible client. `tests/fakes.py::FakeMqttClient` and
  `publisher.DryRunClient` are drift-guarded against `paho.mqtt.client.Client`.
- Clean room: BatteryHub and pips are GPL-3.0. Don't open or copy their sources.
- Tests are named after the spec criteria (`test_ac<N>_*`), so `pytest -k ac14` runs one criterion.
