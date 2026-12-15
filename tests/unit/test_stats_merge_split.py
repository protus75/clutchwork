"""Only recorded admission decisions classify merge timings."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Tests that merge stage timings are split into clean and post-rebase-regate buckets only when an admission decision recorded an explicit regate flag.
# relates: [clutch/artifacts.py, clutch/driver.py, clutch/help.py, clutch/merge.py, clutch/mergequeue.py, clutch/runner.py, clutch/stages.py, clutch/stats.py]
# owner: engine
# verified: d0728122
# hash: 01433544fdd33be4bba5d5a8fdace27a89ba416bfb51679125f966ca6dab5406

from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from clutch import merge, runner, stages
from clutch.artifacts import Cost, Finding, StageResult
from clutch.driver import Driver
from clutch.help import topic_text
from clutch.mergequeue import MergeQueue
from clutch.stats import project_stats
from tests.fakes import FakeClock, FakeJournal
from tests.git_fake import GitFake

NOW = datetime(2026, 1, 8, 12, tzinfo=UTC)


def pair(stem, minutes, *, surface="merge", offset=0, **fields):
    common = {"surface": surface, "stem": stem, "attempt": 0}
    begin = NOW - timedelta(hours=1) + timedelta(minutes=offset)
    return [dict(common, event="stage_start", ts=begin.isoformat()), dict(common, event="stage_end", ts=(begin + timedelta(minutes=minutes)).isoformat(), **fields)]


def test_split_and_unchanged_journal_durations():
    records = pair("clean", 5, regate=False) + pair("regate-a", 10, regate=True) + pair("regate-b", 20, regate=True)
    clock = FakeClock(NOW - timedelta(minutes=40))
    journal = FakeJournal(clock)
    journal.append(stages.EventType.STATE_TRANSITION, {"to": "running"}, ticket="clean")
    journal.append(stages.EventType.EFFECT_COMPLETION, {}, ticket="clean", key="llm/clean/0/review/0/1")
    clock.advance(7 * 60)
    journal.append(stages.EventType.STATE_TRANSITION, {"to": "merged"}, ticket="clean")
    result = project_stats(journal.read(), {}, {}, now=NOW, window="7d", stage_events=records)
    # Swapped buckets, double counting, seconds as minutes or nearest-rank percentiles differ.
    assert result["merge_split"] == {
        "clean": {"n": 1, "total_hours": pytest.approx(5 / 60), "p50": 5.0, "p90": 5.0},
        "post_rebase_regate": {"n": 2, "total_hours": 0.5, "p50": 15.0, "p90": 19.0},
    }
    # Using the engine interval instead of the journal's review-to-merge interval gives 5.
    assert result["durations"]["merge"] == {"n": 1, "p50": 7.0, "p90": 7.0, "max": 7.0}


@pytest.mark.parametrize(
    "excluded",
    [
        pair("legacy", 13),
        pair("refused", 13, regate=None),
        pair("invalid", 13, regate="false"),
        pair("check", 13, surface="check", regate=True),
        pair("old", 13, offset=-8 * 24 * 60, regate=False),
        pair("future", 13, offset=61, regate=True),
    ],
)
def test_only_explicit_merge_booleans_in_window_count(excluded):
    records = pair("clean", 5, regate=False) + pair("regate", 10, regate=True)
    baseline = project_stats([], {}, {}, now=NOW, window="7d", stage_events=records)["merge_split"]
    # Each row passes every other filter; removing its filter adds a distinct duration.
    assert project_stats([], {}, {}, now=NOW, window="7d", stage_events=records + excluded)["merge_split"] == baseline


def test_empty_buckets_and_help():
    result = project_stats([], {}, {}, now=NOW, window="7d")
    # Omitted buckets or non-null empty percentiles differ from this complete empty shape.
    assert result["merge_split"] == {name: {"n": 0, "total_hours": 0.0, "p50": None, "p90": None} for name in ("clean", "post_rebase_regate")}
    # Reusing the general duration help loses the admission distinction.
    assert topic_text("stat.merge_split") == "Splits merge stage durations into clean merges and merges that re-ran the post-rebase gates."


@pytest.mark.asyncio
@pytest.mark.parametrize("early", [False, True])
@pytest.mark.parametrize("skip", [False, True])
@pytest.mark.parametrize("refusal", [False, True])
async def test_admit_marks_both_ok_returns_only(monkeypatch, early, skip, refusal):
    clock = FakeClock(NOW)
    ctx = SimpleNamespace(
        repo=Path("repo"),
        worktree=lambda stem: Path("work"),
        git=GitFake(rev_parse="tree"),
        driver=SimpleNamespace(clock=clock, journal=FakeJournal(clock), effects=SimpleNamespace(recorded=lambda key: [])),
    )
    evidence = SimpleNamespace(changed_files=["code.py"])
    monkeypatch.setattr(stages, "ticket_change_findings", AsyncMock(return_value=[]))
    monkeypatch.setattr(merge, "main_code_unchanged", AsyncMock(return_value=skip))
    monkeypatch.setattr(stages, "gather_safety_evidence", AsyncMock(return_value=evidence))
    monkeypatch.setattr(stages, "gather_evidence", AsyncMock(return_value=evidence))
    monkeypatch.setattr(merge, "read_candidate", lambda *args: None)
    monkeypatch.setattr(stages, "check_severity", lambda *args: None)
    monkeypatch.setattr("clutch.mergequeue.run_gates", lambda *args, **kwargs: SimpleNamespace(hard_failures=[], findings=[]))
    monkeypatch.setattr(stages, "served_review", AsyncMock(return_value=(None, None)))
    finding = Finding(code="blocked", message="overlap", paved_road="clear overlap")
    monkeypatch.setattr(merge, "dirty_overlap", AsyncMock(return_value=[finding] if refusal else []))
    monkeypatch.setattr(merge, "write_squash", AsyncMock(return_value=None))
    monkeypatch.setattr(merge, "retire", AsyncMock())
    queue = MergeQueue(ctx, escalate=lambda event: None)
    monkeypatch.setattr(queue, "host_checks", AsyncMock(return_value=([], [])))
    result = await queue._admit(SimpleNamespace(stem="one"), 0, receipt=not early, tree_check=not early, safety_tier=False, strategy_scope=False, conflict_facts=False)
    # Missing either return's marker, inverting skip or marking a refused result differs.
    expected = ("gate_failed", None) if refusal else ("ok", not skip)
    assert (result.outcome, result.regate) == expected


@pytest.mark.asyncio
@pytest.mark.parametrize("regate", [False, True, None])
async def test_runner_emits_flags_and_omits_unknown(monkeypatch, regate):
    records = []
    driver = SimpleNamespace(_open_stage=None, log=SimpleNamespace(event=lambda event, **fields: records.append(dict(event=event, **fields))))
    driver.stage = lambda **kwargs: Driver.stage(driver, **kwargs)
    ctx = SimpleNamespace(driver=driver, boundary=SimpleNamespace(run=object(), next_stage=None))
    result = StageResult(outcome="ok", artifact=None, findings=[], cost=Cost(), regate=regate)
    completed = stages.StagesRun(attempt=3, results={"review": result}, ticket_sha="ticket")
    monkeypatch.setattr(runner, "run_stages", AsyncMock(return_value=completed))
    monkeypatch.setattr(runner, "ticket_change_findings", AsyncMock(return_value=[]))
    await runner.drive(ctx, SimpleNamespace(stem="one"), admission=AsyncMock(return_value=result))
    # Truthiness drops False; unconditional forwarding leaks null; ignoring the result drops True.
    assert [record for record in records if record["event"] == "stage_end"] == [
        dict(event="stage_end", stem="one", attempt=3, surface="merge", outcome="ok", **({"regate": regate} if regate is not None else {}))
    ]
