"""Pure pairing and wall-clock calculations for engine stage events."""

from collections import defaultdict, deque
from datetime import datetime


def stage_intervals(records):
    pending = defaultdict(deque)
    intervals = []
    for record in records:
        if not isinstance(record, dict) or record.get("event") not in {"stage_start", "stage_end"}:
            continue
        try:
            key = (record["surface"], record["stem"], record["attempt"])
            hash(key)
            timestamp = datetime.fromisoformat(record["ts"])
            if timestamp.utcoffset() is None:
                continue
        except KeyError, TypeError, ValueError:
            continue
        if record["event"] == "stage_start":
            pending[key].append((timestamp, record))
        elif pending[key]:
            start, fields = pending[key].popleft()
            if timestamp >= start:
                intervals.append((*key, start, timestamp, {**fields, **record}))
    return intervals


def union_seconds(intervals):
    spans = sorted((row[3], row[4]) for row in intervals)
    total = 0.0
    end = None
    for start, stop in spans:
        if end is None or start > end:
            total += (stop - start).total_seconds()
            end = stop
        elif stop > end:
            total += (stop - end).total_seconds()
            end = stop
    return total


def concurrency_seconds(intervals, surface):
    points = defaultdict(lambda: [0, 0])
    for name, _, _, start, end, _ in intervals:
        points[start][0] += 1
        points[end][0] -= 1
        if name == surface:
            points[start][1] += 1
            points[end][1] -= 1
    result = {"0": 0.0, "1": 0.0, "2+": 0.0}
    active = selected = 0
    previous = None
    for moment, (change, selected_change) in sorted(points.items()):
        if previous is not None and active:
            result[str(selected) if selected < 2 else "2+"] += (moment - previous).total_seconds()
        active += change
        selected += selected_change
        previous = moment
    return result
