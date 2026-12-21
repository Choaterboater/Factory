# Build notes (builder → test/review)

Date: 2026-12-21. All 21 acceptance criteria are implemented. Tests are named `test_ac<N>_*`, so
`python -m pytest -q -k ac16` checks one criterion. Gates: `ruff` is clean, `compileall` passes and 98 tests pass. Nothing is
skipped on this PC.

## Where the build departs from the spec, and why

1. **Connected state: the AEP query is bounded (fact 6 was not reliable).** On this PC the
   paired-AEP query (`System.Devices.Aep.IsPaired:=...`) took exactly **60 s**, every time after the
   first probe. It still did when restricted to the Bluetooth protocol IDs. Unbounded, it made
   `btbattery list --json` look hung. The reader now runs the AEP query alongside the devnode
   query and caps it at 5 s (`reader_winrt.AEP_TIMEOUT_S`). Merge rule 5 becomes: AEP `IsConnected`
   if the AEP answered with a non-None value; otherwise True if any devnode of that address has
   `{83da6326-97a6-4088-9453-a1923f573b29} 15` = True; otherwise False. That devnode key is present
   (Boolean False) on the MX Master devnode (`Get-PnpDeviceProperty`). Whether it turns True when the
   device connects still needs a device switched on; see the hardware checks below.
   `test_connected_from_aep_and_devnode_fallback` pins the rule.
2. **`last_seen` after a vanish.** "Differs from the previous poll's value" is compared against the
   last value ever seen for that address, not against an absence. A device that reappears with the
   same cached value is therefore not "fresh". This is the honest choice, and the Hypothesis shadow
   model uses the same rule.
3. **`publish`** always does a single poll. `--once` is accepted on it (as the README usage shows)
   and on `run`. `run --polls N` ends with a clean shutdown, which publishes agent `offline`, like Ctrl+C.
4. **Unreachable broker at start:** a refused `connect()` is logged, and paho's loop thread keeps
   retrying. `publish` gives up after 10 s with exit 1, and `run` keeps going.
5. **Model-based test (AC16):** "advance the clock" means time passes inside the run loop, with a
   poll at least every 60 s and one at the end of the advance. Without that, invariants (b) and (c)
   can't hold, because the agent only evaluates at polls. Mutation check: changing the first-poll
   rule, the heartbeat, the vanish handling, discovery republish or availability-on-change makes the
   test fail. Not clearing the discovery cache on reconnect is an equivalent mutant, because
   reconnect always republishes all discovery.

## Hardware checks (no broker on this PC)

- Every check in SPEC "Check on real devices", plus: confirm the devnode key `{83da…} 15` turns
  True while a mouse is connected, and how often the AEP query answers within 5 s.
- `via_device: btbattery_{node}` points at a device id the agent doesn't announce itself (as the
  spec asks). Watch HA's log for a via_device warning.
