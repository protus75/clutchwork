"""Admitted stage evidence survives reruns independently of ticket-plane effects."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Checks that check invoices and review records are journaled as attempt-scoped signals, that the latest rerun invoice wins, and that retro, stats and triage readers ignore ticket-plane completions.
# relates: [clutch/artifacts.py, clutch/config.py, clutch/gates.py, clutch/git.py, clutch/journal.py, clutch/retro.py, clutch/stages.py, clutch/stats.py]
# owner: engine
# verified: 2b6ddfa9
# hash: f6621ddab2d4a53ce9e1c4be767f0bab51272b620dde9e1c084c185d891eca85

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from clutch import retro, stages, stats, triage
from clutch.artifacts import Cost, ReviewVerdict, StageResult
from clutch.config import Retro
from clutch.gates import GateReport
from clutch.git import GitError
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
    monkeypatch.setattr(stages, "lift_outbox", AsyncMock())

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


@pytest.mark.parametrize("invalid", [True, False])
async def test_check_lift_refusal_journals_no_invoice(rig, invalid):
    ctx, _, check = rig
    stages.lift_outbox.side_effect = stages.ArtifactInvalid(ctx.repo / "report", ValueError("invalid")) if invalid else GitError(["git"], 1, "", "failed")
    result = await check(True)
    # Reject retaining the green gate result or publishing before lift.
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
    await stages.review(ctx, ticket, None, attempt=3)
    written = stages.read_review(ctx.fs.write.call_args.args[1].decode())
    # Reject journaling only the model verdict without the written provenance.
    assert [(e.type, e.ticket, e.body) for e in ctx.driver.journal.read()] == [(EventType.SIGNAL, "work", {"signal": "review_record", "attempt": 3, "review": written.model_dump(mode="json")})]


async def test_readers_ignore_ticket_plane_completions(rig):
    ctx, _, check = rig
    invoice = (await check(True)).artifact
    commit = "a" * 40
    ctx.git = GitFake(_run=invoice.model_dump_json(), merge_base=commit)
    journal = FakeJournal()
    journal.append(EventType.EFFECT_COMPLETION, {"result": {"commit": commit}}, ticket="work", key="ticket-plane/work/3/checks")
    # A readable, passing legacy invoice would contribute to every projection.
    assert await projections(ctx, journal) == ([], [], {})
    assert ctx.git.calls == []
