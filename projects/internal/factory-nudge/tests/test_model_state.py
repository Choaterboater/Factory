"""Criterion 16: model-based test of the re-alert rule against the real poll code."""

from __future__ import annotations

import json
import tempfile
from datetime import timedelta
from pathlib import Path

from hypothesis import given, settings
from hypothesis import strategies as st

from conftest import FakePublisher
from factory_nudge.db import Snapshot
from factory_nudge.poll import poll
from factory_nudge.rules import Settings, fingerprint, first_line, parse_ts

GROUPS = ["pr create failed: HTTP 401", "checks still failing", "interrupted: the factory service stopped"]
FPS = [fingerprint("unshipped", first_line(g)) for g in GROUPS]
T0 = parse_ts("2026-12-25T00:00:00+00:00")
DONE = (T0 - timedelta(days=1)).isoformat()
SETTINGS = Settings(min_gap=timedelta(minutes=60), remind_after=timedelta(hours=24))

actions = st.one_of(
    st.tuples(st.just("advance"), st.integers(1, 120)),
    st.tuples(st.just("count"), st.integers(0, len(GROUPS) - 1), st.integers(1, 6)),
    st.tuples(st.just("clear"), st.integers(0, len(GROUPS) - 1)),
    st.tuples(st.just("fail"), st.integers(0, len(GROUPS) - 1)),
    st.tuples(st.just("recover"), st.integers(0, len(GROUPS) - 1)),
)


def snapshot(counts: dict[int, int]) -> Snapshot:
    builds = [
        {"id": len(GROUPS) * 10 * g + i, "key": f"g{g}/k{i}", "status": "unshipped", "error": GROUPS[g],
         "finished_at": DONE}
        for g, n in counts.items() for i in range(n)
    ]
    return Snapshot(builds=builds)


def load(path: Path) -> dict:
    return json.loads(path.read_text())["alerts"] if path.exists() else {}


@settings(max_examples=300, deadline=None)
@given(st.lists(actions, min_size=1, max_size=25))
def test_realert_model(steps):
    with tempfile.TemporaryDirectory() as tmp:
        st_path = Path(tmp) / "state.json"
        pub = FakePublisher()
        now = T0
        counts: dict[int, int] = {}
        last_published_count: dict[str, int] = {}
        for step in steps:
            kind = step[0]
            if kind == "advance":
                now += timedelta(minutes=step[1])
            elif kind == "count":
                counts[step[1]] = step[2]
            elif kind == "clear":
                counts.pop(step[1], None)
            elif kind == "fail":
                pub.fail.add(FPS[step[1]])
            else:
                pub.fail.discard(FPS[step[1]])

            before = load(st_path)
            n_calls = len(pub.calls)
            result = poll(lambda c=dict(counts): snapshot(c), pub, now, SETTINGS, st_path)
            after = load(st_path)
            calls = pub.calls[n_calls:]

            # (d) no fingerprint sent twice in one poll
            sent = [c["fingerprint"] for c in calls]
            assert len(sent) == len(set(sent))

            for c in calls:
                fp = c["fingerprint"]
                if c["priority"] != 4:
                    assert fp not in after  # resolved and removed
                    last_published_count.pop(fp, None)
                    continue
                n = int(c["title"].split()[0])
                prev = before.get(fp)
                # (a) a non-first send with a changed count respects min_gap
                if prev is not None and prev["count"] != n:
                    assert now - parse_ts(prev["last_sent"]) >= SETTINGS.min_gap
                last_published_count[fp] = n

            # (b) state count equals the count of the last successful publish
            for fp, entry in after.items():
                assert entry["count"] == last_published_count[fp]

            # (c) a failed publish leaves that fingerprint's state byte-identical
            for fp, _ in result.failed:
                assert json.dumps(before.get(fp), sort_keys=True) == json.dumps(after.get(fp), sort_keys=True)
