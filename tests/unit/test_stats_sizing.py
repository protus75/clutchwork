"""Sizing uses journaled invoices, recorded stages and existing attempt/check samples."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Tests the sizing section of `clutch view stats`. It checks the diff-size bucket edges, first-pass yield, attempt means, implement and check/merge timing medians, AI share, how incomplete implements are broken down by verdict and cause, the empty shape, the tree and help text, and that collection keeps one invoice per attempt.
# relates: [clutch/help.py, clutch/journal.py, clutch/stages.py, clutch/stats.py]
# owner: engine
# verified: 2b6ddfa9
# hash: 96aca99661ee160eb13fc35071db607a48e95e2a045b4eb19c04be23cf26b45f

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from clutch.help import topic_text
from clutch.journal import Event, EventType
from clutch.stages import Invoice
from clutch.stats import collect_stats, project_stats, stats_tree
from tests.git_fake import GitFake

NOW = datetime(2026, 1, 8, 12, tzinfo=UTC)
BASE = NOW - timedelta(hours=1)
BUCKETS = ("0-50", "51-150", "151-350", "351-700", "701+")
EMPTY_ROW = dict(tickets=0, first_pass_yield=None, attempts_mean=None, implement_minutes_p50=None, check_merge_minutes_p50=None, ai_share=None)


def event(minute, stem, body, *, typ=EventType.STATE_TRANSITION, key=None):
    return Event(1, typ, (BASE + timedelta(minutes=minute)).isoformat(), stem, key, body)


def checked(minute, stem, attempt=0):
    return event(minute, stem, {"signal": "check_invoice", "attempt": attempt}, typ=EventType.SIGNAL)


def invoice(stem, lines, changed_files=("code.py",)):
    return Invoice(produced_by_spec_version=1, produced_at_sha="head", stem=stem, passed=True, changed_files=list(changed_files), inserted_lines=lines, bypassed=[], reports=[])


def pair(surface, stem, begin, end, attempt=0):
    return [dict(event=kind, surface=surface, stem=stem, attempt=attempt, ts=(BASE + timedelta(minutes=minute)).isoformat()) for kind, minute in (("stage_start", begin), ("stage_end", end))]


def project(events=(), checks=None, records=()):
    return project_stats(list(events), {}, checks or {}, now=NOW, window="7d", stage_events=records)["sizing"]


@pytest.mark.parametrize("lines,bucket", [(0, "0-50"), (50, "0-50"), (51, "51-150"), (150, "51-150"), (151, "151-350"), (350, "151-350"), (351, "351-700"), (700, "351-700"), (701, "701+")])
def test_inclusive_size_edges(lines, bucket):
    report = checked(2, "one")
    result = project([report], {(report.ticket, report.body["attempt"]): invoice("one", lines)})
    # Shifted boundaries, using changed-file count, or duplicating a ticket changes this map.
    assert {name: row["tickets"] for name, row in result["buckets"].items()} == {name: int(name == bucket) for name in BUCKETS}


def test_merged_yield_and_attempt_mean():
    events, checks = [], {}
    for stem, attempts in (("one", 1), ("two", 1), ("three", 3)):
        for attempt in range(attempts):
            events.extend([event(attempt * 10, stem, {"to": "running"}), event(attempt * 10 + 5, stem, {"to": "merged" if attempt == attempts - 1 else "incomplete", "stage": "review"})])
        report = checked(30, stem)
        events.append(report)
        checks[(report.ticket, report.body["attempt"])] = invoice(stem, 100)
    result = project(sorted(events, key=lambda e: e.ts), checks)["buckets"]
    # Counting only one attempt per ticket or averaging unrounded/over all buckets differs.
    assert (result["51-150"]["tickets"], result["51-150"]["first_pass_yield"], result["51-150"]["attempts_mean"]) == (3, 0.667, 1.667)
    # An empty cohort has unknown yield, rather than zero yield.
    assert result["0-50"] == EMPTY_ROW


def test_stage_and_attempt_timing():
    report = checked(5, "one")
    events = [
        event(0, "one", {"to": "running"}),
        event(2, "one", {}, typ=EventType.EFFECT_COMPLETION, key="llm/one/0/implement/0/1"),
        report,
        event(5, "one", {}, typ=EventType.EFFECT_INTENT, key="llm/one/0/review/0/1"),
        event(8, "one", {}, typ=EventType.EFFECT_COMPLETION, key="llm/one/0/review/0/1"),
        event(10, "one", {"to": "merged"}),
    ]
    records = pair("implement", "one", 0, 2) + pair("merge", "one", 9, 10)
    row = project(events, {(report.ticket, report.body["attempt"]): invoice("one", 75)}, records)["buckets"]["51-150"]
    # Seconds-as-minutes, attempt-minus-AI gates (8), journal merge (2), or separate medians differ.
    assert (row["implement_minutes_p50"], row["check_merge_minutes_p50"], row["ai_share"]) == (2.0, 4.0, 0.2)


def test_bucket_ai_share_is_ratio_of_sums_and_gate_pairs_precede_median():
    events, checks, records = [], {}, []
    for stem, duration, ai, check, merge in (("one", 10, 2, 3, 1), ("two", 30, 9, 2, 10)):
        report = checked(ai + check, stem)
        events += [
            event(0, stem, {"to": "running"}),
            event(ai, stem, {}, typ=EventType.EFFECT_COMPLETION, key=f"llm/{stem}/0/implement/0/1"),
            report,
            event(ai + check, stem, {}, typ=EventType.EFFECT_INTENT, key=f"llm/{stem}/0/review/0/1"),
            event(duration, stem, {"to": "merged"}),
        ]
        checks[(report.ticket, report.body["attempt"])] = invoice(stem, 100)
        records += pair("implement", stem, 0, ai) + pair("merge", stem, duration - merge, duration)
    row = project(sorted(events, key=lambda e: e.ts), checks, records)["buckets"]["51-150"]
    # Averaging ticket shares gives .25; pooling check and merge separately gives 2.5.
    assert (row["ai_share"], row["implement_minutes_p50"], row["check_merge_minutes_p50"]) == (0.275, 5.5, 8.0)


def test_incomplete_latest_verdict_and_attempt_specific_diff():
    events, checks, records = [], {}, []
    for stem, changed in (("split", ()), ("none", ("code.py",))):
        report = checked(1, stem)
        events += [event(0, stem, {"to": "running"}), report, event(2, stem, {"to": "incomplete", "stage": "implement"})]
        checks[(report.ticket, report.body["attempt"])] = invoice(stem, 0, changed)
        records += pair("implement", stem, 0, 0.75)
    events += [event(3, "split", {"signal": "diagnosis", "verdict": "retry"}, typ=EventType.SIGNAL), event(4, "split", {"signal": "diagnosis", "verdict": "split"}, typ=EventType.SIGNAL)]
    # A later attempt's non-empty diff must not replace attempt zero's empty invoice for fast-quit.
    later = checked(5, "split", 1)
    events.append(later)
    checks[(later.ticket, later.body["attempt"])] = invoice("split", 75)
    result = project(sorted(events, key=lambda e: e.ts), checks, records)
    # First diagnosis, all verdict signals, latest diff or duration-only classification each differs.
    assert result["incomplete_implement"] == {"by_verdict": {"split": 1, "retry": 0, "escalate": 0, "none": 1}, "by_cause": {"fast_quit": 1, "timeout_or_cap": 1}}


@pytest.mark.parametrize("minutes,has_check,stage,verdict", [(1, True, "implement", "retry"), (0.75, False, "implement", "escalate"), (0.75, True, "review", "split")])
def test_incomplete_requires_short_interval_empty_invoice_and_implement_terminal(minutes, has_check, stage, verdict):
    report = checked(1, "one")
    events = [event(0, "one", {"to": "running"}), report, event(2, "one", {"to": "incomplete", "stage": stage}), event(3, "one", {"signal": "diagnosis", "verdict": verdict}, typ=EventType.SIGNAL)]
    result = project(events, {(report.ticket, report.body["attempt"]): invoice("one", 0, ())} if has_check else {}, pair("implement", "one", 0, minutes))
    count = int(stage == "implement")
    # <=60s, assuming a missing invoice is empty, or including review failures changes the breakdown.
    assert result["incomplete_implement"] == {
        "by_verdict": {name: count if name == verdict else 0 for name in ("split", "retry", "escalate", "none")},
        "by_cause": {"fast_quit": 0, "timeout_or_cap": count},
    }


def test_latest_in_window_invoice_wins_and_missing_reports_are_excluded():
    reports = [checked(-8 * 24 * 60, "old"), checked(1, "one"), checked(2, "one", 1), checked(61, "one", 2)]
    checks = {(e.ticket, e.body["attempt"]): invoice(e.ticket, size) for e, size in zip(reports, (701, 50, 351, 701), strict=True)}
    events = reports + [event(3, "missing", {"to": "merged"})]
    result = project(sorted(events, key=lambda e: e.ts), checks)
    # First-report, all-report, future-report and out-of-window-report classification each differs.
    assert {name: row["tickets"] for name, row in result["buckets"].items()} == dict(zip(BUCKETS, (0, 0, 0, 1, 0), strict=True))


def test_empty_shape_tree_and_help():
    stats = project_stats([], {}, {}, now=NOW, window="7d")
    # Dropped keys and zero-valued unknown metrics break the full empty contract.
    assert stats["sizing"] == {
        "buckets": dict.fromkeys(BUCKETS, EMPTY_ROW),
        "incomplete_implement": {"by_verdict": {"split": 0, "retry": 0, "escalate": 0, "none": 0}, "by_cause": {"fast_quit": 0, "timeout_or_cap": 0}},
    }
    row = next(row for row in stats_tree(stats) if row["label"] == "sizing")
    # A renderer omitting sizing or its empty buckets cannot display this ordered list.
    assert [child["label"] for child in row["children"][0]["children"]] == list(BUCKETS)
    # Reusing generic cycle help loses both size and incomplete-cause explanations.
    assert row["tooltip"] == topic_text("stat.sizing") == "Breaks ticket outcomes, timing and AI share down by diff size, and incomplete implements by diagnosis verdict and cause."


@pytest.mark.asyncio
async def test_collect_preserves_each_attempt_invoice(monkeypatch):
    reports = [checked(1, "one"), checked(5, "one", 1)]
    events = [event(0, "one", {"to": "running"}), reports[0], event(2, "one", {"to": "incomplete", "stage": "implement"}), reports[1]]
    for report, item in zip(reports, [invoice("one", 0, ()), invoice("one", 701)], strict=True):
        report.body["invoice"] = item.model_dump(mode="json")
    records = pair("implement", "one", 0, 0.75)

    def read_bytes(path):
        if path.name == "engine.log":
            return "\n".join(json.dumps(row) for row in records).encode()
        raise FileNotFoundError(path)

    monkeypatch.setattr(Path, "read_text", lambda path: "---\nkind: feature\n---\n")
    checkout = SimpleNamespace(repo=Path("repo"), config=SimpleNamespace(state_dir=Path("state")), git=GitFake(), fs=SimpleNamespace(read_bytes=read_bytes))
    result = await collect_stats(checkout, events, NOW, "7d")
    # Keeping only the last invoice loses the fast-quit evidence for attempt zero.
    assert (result["sizing"]["buckets"]["701+"]["tickets"], result["sizing"]["incomplete_implement"]["by_cause"]) == (1, {"fast_quit": 1, "timeout_or_cap": 0})
