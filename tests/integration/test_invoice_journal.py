"""Admitted stage evidence survives reruns independently of ticket-plane effects."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Checks that check invoices and review records are journaled as attempt-scoped signals, that the latest rerun invoice wins, and that retro, stats and triage readers ignore ticket-plane completions.
# relates: [clutch/artifacts.py, clutch/config.py, clutch/gates.py, clutch/git.py, clutch/journal.py, clutch/retro.py, clutch/stages.py, clutch/stats.py]
# owner: engine
# verified: e6fac1ac
# hash: e66915971ddc38aaefaf303d47572240a168c6d35b127a226e05e60c5f6b1c33

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from clutch import retro, scorecard, stages, stats, triage
from clutch.artifacts import Cost, ReviewVerdict, StageResult
from clutch.config import Retro
from clutch.gates import GateReport
from clutch.journal import EventType
from tests.fakes import FakeJournal
from tests.git_fake import GitFake

pytestmark = pytest.mark.asyncio


@pytest.fixture
def rig(tmp_path, monkeypatch):
    journal = FakeJournal()
    driver = SimpleNamespace(journal=journal, clock=journal.clock, provider_wait=lambda *_: 0)
    config = SimpleNamespace(review=SimpleNamespace(autofix=[]), meta=SimpleNamespace(paths=[]), retro=Retro(), state_dir=tmp_path)
    fs = Mock()
    fs.read_bytes.side_effect = FileNotFoundError
    ctx = SimpleNamespace(driver=driver, repo=tmp_path, git=GitFake(rev_parse="head"), config=config, fs=fs, worktree=lambda _: tmp_path)
    ticket = SimpleNamespace(stem="work", verification=[], stuck_minutes=3, expected_minutes=2, frontmatter=SimpleNamespace(kind="feature", gate_bypass=[], agent_tier="low", agent_effort="low"))
    monkeypatch.setattr(Path, "read_text", lambda path: "---\nkind: feature\n---\n")
    monkeypatch.setattr(stages, "check_candidates", AsyncMock(return_value=[]))
    monkeypatch.setattr(stages, "check_hosts", AsyncMock(return_value=([], [])))
    monkeypatch.setattr(stages, "check_severity", lambda *_: {})

    async def check(passed):
        command = stages.CommandResult(argv=["test"], rc=0 if passed else 1, tail="", seconds=120 if passed else 30)
        evidence = SimpleNamespace(is_graphics=False, changed_files=["a.py"], inserted_lines=8, head_sha="head", verification=[command])
        evidence.model_copy = lambda **_: evidence
        monkeypatch.setattr(stages, "gather_evidence", AsyncMock(return_value=evidence))
        report = GateReport(code="lint", verdict="pass" if passed else "fail")
        gates = SimpleNamespace(passed=passed, reports=[report], hard_failures=[] if passed else [report], findings=[])
        monkeypatch.setattr(stages, "run_gates", lambda *args, **kwargs: gates)
        return await stages._check(ctx, ticket, SimpleNamespace(outcome="ok"), attempt=3)

    return ctx, ticket, check


@pytest.mark.parametrize("passed", [True, False])
async def test_check_journals_admitted_invoice(rig, passed):
    ctx, _, check = rig
    result = await check(passed)
    # Reject omitted failures, duplicate signals and mismatched attempt or payload.
    assert result.artifact.passed is passed
    assert [(e.type, e.ticket, e.body) for e in ctx.driver.journal.read()] == [
        (EventType.SIGNAL, "work", {"signal": "check_invoice", "attempt": 3, "invoice": result.artifact.model_dump(mode="json")})
    ]


async def test_invalid_report_journals_no_invoice(rig, monkeypatch):
    ctx, _, check = rig
    report = Mock(name="report")
    report.name = next(iter(stages.KNOWN_ARTIFACTS))
    report.read_bytes.return_value = b"{}"
    report.relative_to.return_value = Path("tickets/work") / report.name
    monkeypatch.setattr(stages, "_registered_files", lambda _: [report])
    result = await check(True)
    # A green gate result cannot bypass report validation.
    assert (result.outcome, result.artifact.passed, ctx.driver.journal.read()) == ("gate_failed", False, [])


async def projections(ctx, journal):
    events = journal.read()
    window = retro.project_window(events)
    evidence = await retro.production_evidence(window, ctx)
    projection = await stats.collect_stats(ctx, events, journal.clock(), "1d")
    candidate = dict(ticket="work", reviewed_sha="head", commit="merged")
    journal.append(EventType.EFFECT_COMPLETION, {"result": {"commit": "merged"}}, ticket="work", key="merge/work/3")
    surfaces = await triage._passed_surfaces(ctx, candidate, journal.read())
    return surfaces, evidence["check_observations"], projection["verification"]


async def test_rerun_same_attempt_uses_latest_invoice(rig):
    ctx, _, check = rig
    await check(False)
    await check(True)
    journal = ctx.driver.journal
    # Reject memoizing the first body, retaining the failed gate or billing both timings.
    assert [e.body["invoice"]["passed"] for e in journal.read()] == [False, True]
    window = retro.project_window(journal.read())
    await retro.production_evidence(window, ctx)
    # Counting both invoices would charge the failed gate as a catch.
    [row] = scorecard.project_scorecard(window).surfaces
    assert (row.surface, row.evaluated_tickets, row.catches) == ("lint", 1, 0)
    surfaces, observations, verification = await projections(ctx, journal)
    assert surfaces == ["lint"]
    assert observations == [("work", "lint", "pass", False)]
    assert verification == {"test": {"n": 1, "p50": 2, "p90": 2, "max": 2}}


async def test_review_journals_record(rig, monkeypatch):
    ctx, ticket, _ = rig
    verdict = ReviewVerdict(verdict="approve", summary="ready", findings=[])
    ctx.driver.run = AsyncMock(return_value=StageResult(outcome="ok", artifact=verdict, findings=[], cost=Cost(provider="test", model="model")))
    monkeypatch.setattr(stages, "panel_members", lambda *_: ())
    monkeypatch.setattr(stages, "review_stage", lambda *_: (None, SimpleNamespace(meta=SimpleNamespace(version="1.0"))))
    journal = ctx.driver.journal
    journal.append(EventType.EFFECT_COMPLETION, {"result": {"text": verdict.model_dump_json()}}, ticket="work", key="llm/work/3/review/3/1")
    await stages.review(ctx, ticket, None, attempt=3)
    written = stages.read_review(ctx.fs.write.call_args.args[1].decode())
    # Reject journaling only the model verdict without the written provenance.
    assert [(e.type, e.ticket, e.body) for e in journal.read()[1:]] == [(EventType.SIGNAL, "work", {"signal": "review_record", "attempt": 3, "review": written.model_dump(mode="json")})]
    # Escape attribution must see the approval even with no Git evidence.
    surfaces, _, _ = await projections(ctx, journal)
    assert surfaces == ["review"]


async def test_readers_require_invoice_signal(rig):
    ctx, _, _ = rig
    journal = FakeJournal()
    assert await projections(ctx, journal) == ([], [], {})
    assert ctx.git.calls == []
