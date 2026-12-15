# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Unit tests for the stats utilization projection: wall-time concurrency, session gaps, solo vs. overlapped check durations, stage-event pairing, empty tree, and reading rotated engine logs.
# relates: [clutch/stagetimes.py, clutch/stats.py]
# owner: engine
# verified: e5d83bb8
# hash: 16193a9af4911a53921a2a318b0e3f5e8f60aa2e68072ebb3be2670fcc285ceb
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from clutch.stagetimes import stage_intervals
from clutch.stats import collect_stats, project_stats, stats_tree

NOW = datetime(2026, 1, 8, 12, tzinfo=timezone.utc)
BASE = NOW - timedelta(hours=2)


def pair(surface, stem, start, end):
    common = {"surface": surface, "stem": stem, "attempt": 0}
    return [dict(common, event=event, ts=(BASE + timedelta(minutes=minute)).isoformat()) for event, minute in (("stage_start", start), ("stage_end", end))]


def projection(records):
    return project_stats([], {}, {}, now=NOW, window="7d", stage_events=records)["utilization"]


def test_wall_time_concurrency():
    records = pair("implement", "a", 0, 30) + pair("implement", "b", 10, 20) + pair("implement", "c", 25, 40)
    result = projection(records)
    assert result["busy_hours"] == pytest.approx(40 / 60)
    assert result["implement_concurrency_pct"] == {"0": 0.0, "1": 62.5, "2+": 37.5}
    assert result["union_hours"]["implement"] == pytest.approx(40 / 60)


def test_sessions_and_gap_boundary():
    first = pair("check", "a", 0, 10)
    separated = projection(first + pair("merge", "b", 41, 51))
    joined = projection(first + pair("merge", "b", 39, 49))
    assert (separated["sessions"], separated["idle_hours"]) == (2, 0.0)
    assert joined["sessions"] == 1
    assert joined["idle_hours"] == pytest.approx(29 / 60)
    assert joined["span_hours"] == pytest.approx(49 / 60)


def test_checks_overlap_and_empty_side():
    records = pair("implement", "a", 0, 10) + pair("check", "b", 5, 15) + pair("check", "c", 20, 27)
    result = projection(records)
    assert result["check_minutes"] == {"solo": {"n": 1, "p50": 7, "p90": 7, "max": 7}, "overlapped": {"n": 1, "p50": 10, "p90": 10, "max": 10}}
    assert projection(records[:4])["check_minutes"]["solo"] is None
    assert result["implement_concurrency_pct"]["0"] == pytest.approx(12 / 22 * 100)


def test_pairing_window_and_unpaired():
    records = pair("check", "a", 0, 10) + pair("merge", "b", 15, 30)[:1]
    records += pair("implement", "old", -11000, -10990) + pair("implement", "future", 115, 125)
    records += [{"event": "stage_start", "ts": "bad"}, "not json"]
    assert projection(records)["busy_hours"] == pytest.approx(10 / 60)
    assert len(stage_intervals(records)) == 3


def test_empty_tree():
    stats = project_stats([], {}, {}, now=NOW, window="7d")
    assert stats["utilization"]["sessions"] == 0
    assert stats["utilization"]["busy_hours"] == 0.0
    assert next(row for row in stats_tree(stats) if row["label"] == "utilization")["children"]


@pytest.mark.asyncio
async def test_collect_reads_rotations_and_skips_bad_json():
    import json
    from pathlib import Path

    records = pair("check", "a", 0, 10)
    files = {"engine.log.3": json.dumps(records[0]).encode(), "engine.log": ("not json\n" + json.dumps(records[1])).encode()}

    class FS:
        def read_bytes(self, path):
            if path.name not in files:
                raise FileNotFoundError(path)
            return files[path.name]

    checkout = SimpleNamespace(config=SimpleNamespace(state_dir=Path("state")), fs=FS())
    result = await collect_stats(checkout, [], NOW, "7d")
    assert result["utilization"]["busy_hours"] == pytest.approx(10 / 60)
