"""Gate timing survives invoicing and folds into retro without changing measurements."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Unit tests that per-gate duration_s is measured per gate, stays optional in invoice serialization, is preserved for host commands in Check, and folds into retro scorecard total hours and p50 columns.
# relates: [clutch/artifacts.py, clutch/config.py, clutch/gates.py, clutch/journal.py, clutch/retro.py, clutch/scorecard.py, clutch/stages.py]
# owner: engine
# verified: 2d82f82d
# hash: 57df545d6e284e7faa238ec9e715618f65dfebcd64ed7b063e53e554d3c63103

import asyncio
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from clutch import gates, stages
from clutch.artifacts import Finding
from clutch.config import Retro
from clutch.gates import GateReport, run_gates
from clutch.journal import Event, EventType
from clutch.retro import RetroArtifact, production_evidence, project_window, render_report
from clutch.scorecard import project_scorecard
from clutch.stages import Invoice
from tests.git_fake import GitFake


def invoice(reports):
    return Invoice(produced_by_spec_version=1, produced_at_sha="head", stem="work", passed=True, changed_files=[], inserted_lines=0, bypassed=[], reports=reports)


def test_each_gate_measures_its_own_elapsed_time(monkeypatch, tmp_path):
    ticks = iter([10.0, 11.25, 30.0, 33.5])
    monkeypatch.setattr(gates, "monotonic", lambda: next(ticks))
    reports = [GateReport(code="first", verdict="pass"), GateReport(code="second", verdict="fail", findings=[Finding(code="second", message="bad", paved_road="fix")])]
    fake_gates = [SimpleNamespace(code=r.code, check=lambda *_, report=r: report) for r in reports]
    result = run_gates(fake_gates, reports[0], tmp_path, severity={"first": "hard", "second": "soft"})
    # Reject missing/zero timing, cumulative timing, and altered verdict/severity routing.
    assert ([(r.duration_s, r.verdict) for r in result.reports], result.hard_failures, result.soft_failures) == ([(1.25, "pass"), (3.5, "fail")], [], [result.reports[1]])


def test_historical_invoice_and_optional_serialization():
    old = invoice([GateReport(code="old", verdict="pass")]).model_dump()
    # Reject serializing a null field into historical report bytes.
    assert "duration_s" not in json.loads(GateReport(code="old", verdict="pass").model_dump_json())
    old["reports"][0].pop("duration_s", None)
    # Reject requiring duration on old invoices or defaulting unknown time to zero.
    assert Invoice.model_validate_json(json.dumps(old)).reports[0].duration_s is None
    # Reject excluding known durations along with unknown durations.
    assert json.loads(GateReport(code="known", verdict="pass", duration_s=7.25).model_dump_json())["duration_s"] == 7.25


def test_check_invoice_preserves_host_command_seconds(monkeypatch, tmp_path):
    ticks = iter([0, 10, 17.25, 20])

    def clock():
        return datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=next(ticks))

    driver = SimpleNamespace(clock=clock, provider_wait=lambda *_: 0, spool=Mock(), redactor=SimpleNamespace(scrub=lambda s: s))
    config = SimpleNamespace(review=SimpleNamespace(autofix=[]), meta=SimpleNamespace(paths=[]))
    ctx = SimpleNamespace(driver=driver, config=config, fs=Mock(), worktree=lambda _: tmp_path, env={}, exec_=SimpleNamespace(run=AsyncMock(return_value=(0, "ok", ""))))
    ticket = SimpleNamespace(stem="work", stuck_minutes=3, verification=[], frontmatter=SimpleNamespace(kind="feature", gate_bypass=[]))
    evidence = SimpleNamespace(is_graphics=False, changed_files=[], inserted_lines=0, head_sha="head", verification=[])
    evidence.model_copy = lambda **_: evidence
    monkeypatch.setattr(stages, "check_candidates", AsyncMock(return_value=[]))
    monkeypatch.setattr(stages, "gather_evidence", AsyncMock(return_value=evidence))
    monkeypatch.setattr(stages, "lift_outbox", AsyncMock())
    monkeypatch.setattr(stages, "CHECK_GATES", ())
    monkeypatch.setattr(stages, "CHECK_ONLY_GATES", ())
    monkeypatch.setattr(stages, "check_severity", lambda *_: {})
    monkeypatch.setattr(stages, "child_env", lambda *_: {})
    monkeypatch.setattr(stages, "triggered_hosts", lambda *_, **__: [(0, SimpleNamespace(results=None, argv=["host"], code="host"))])
    result = asyncio.run(stages._check(ctx, ticket, SimpleNamespace(outcome="ok"), attempt=0))
    persisted = Invoice.model_validate_json(ctx.fs.write.call_args.args[1])
    # Reject using total Check time, omitting the host duration, or losing it on write.
    assert (result.artifact.reports[0].duration_s, persisted.reports[0].duration_s) == (7.25, 7.25)


@pytest.mark.parametrize(("seconds", "hours", "p50"), [((60.0, 120.0, 180.0), 0.1, 120.0), ((0.0, 30.0, 150.0), 0.05, 30.0)])
def test_completed_check_durations_and_rendering(seconds, hours, p50):
    invoices = [invoice([GateReport(code="timed", verdict="pass", duration_s=seconds), GateReport(code="old", verdict="pass")]) for seconds in seconds]
    events = [Event(1, EventType.EFFECT_COMPLETION, "2026-01-01T00:00:00+00:00", "work", f"ticket-plane/work/{i}/checks", {"result": {"commit": str(i)}}) for i in range(3)]
    # A duplicate completion must not charge the last gate twice.
    window = project_window([*events, events[-1]])

    async def read(_repo, *args):
        return invoices[int(args[-1].split(":")[0])].model_dump_json()

    checkout = SimpleNamespace(config=SimpleNamespace(retro=Retro()), git=GitFake(_run=read), repo="unused")
    evidence = asyncio.run(production_evidence(window, checkout))
    # Ignore duration entries not backed by a completion in this window.
    window.check_durations["unfinished"] = (("timed", 999.0),)
    card = project_scorecard(window)
    # Reject dropped collection, cross-gate folding, duplicate billing, wrong units/median,
    # and interpreting missing historical durations as measured zeros.
    assert [(r.surface, r.total_hours, r.p50_seconds) for r in card.surfaces] == [("old", 0.0, None), ("timed", hours, p50)]
    # Reject widening the measurements tuple contract with duration data.
    assert evidence["check_observations"] == [("work", code, "pass", False) for _ in range(3) for code in ("timed", "old")]
    text = render_report(window, evidence, {}, [], RetroArtifact(proposals=[]))
    table = text.split("## Surface scorecard\n\n")[1].splitlines()
    # Reject omitted/reordered columns, misaligned cells, or default-only timing cells.
    assert table == [
        "| Surface | Evaluated tickets | Catches | Escapes | Bypass count | Catch rate | Escape rate | Total hours | p50 seconds | Prune candidate |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
        "| old | 1 | 0 | 0 | 0 | 0.0000 | 0.0000 | 0.0000 | - | false |",
        f"| timed | 1 | 0 | 0 | 0 | 0.0000 | 0.0000 | {hours:.4f} | {p50:.4f} | false |",
    ]
