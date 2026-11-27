"""Time budgets use pytest elapsed time and preserve check findings."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Tests mechanical check soft/hard time budgets: config validation, schema-3 results elapsed writing, removed unit gate, and Check verdicts, findings and suggestions from pytest elapsed time.
# relates: [clutch/box.py, clutch/config.py, clutch/covgate.py, clutch/daemon.py, clutch/seams.py, clutch/stages.py, clutch/testguard.py, clutch/testreport.py]
# owner: engine
# verified: 8cedb72b
# hash: 4914b7f0686d6c4d6ea685d07c31883a1db8490680f897805da6b300d22e39e4

import asyncio
import json
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from clutch import daemon, stages, testguard, testreport
from clutch.box import Box
from clutch.config import ConfigError, MechanicalCheck, _check_references, load_config_text
from clutch.covgate import GateInvalid, parse_gate
from clutch.seams import LocalFileSystem
from tests.config_helpers import VALID


def entry(**kwargs):
    return MechanicalCheck(code="unit", argv=["test"], trigger="always", severity="hard", **kwargs)


def references(value):
    cfg = NS(retro=NS(enabled=False, spikes=NS(kinds=[])), review=NS(mechanical=[value]), providers=[], routing=[], caps=NS(retry=1, diagnosis=1))
    _check_references(Path("config"), cfg)


@pytest.mark.parametrize("field", ["soft_budget_seconds", "hard_budget_seconds"])
@pytest.mark.parametrize("value", [".inf", ".nan", "0", "-1"])
def test_invalid_budget(field, value, tmp_path):
    text = VALID.replace("code: pytest,", f"code: pytest, results: results.json, {field}: {value},")
    with pytest.raises(ConfigError) as exc:
        load_config_text(text, path=tmp_path / "config.yaml", cwd=tmp_path)
    assert exc.value.key == f"review.mechanical.0.{field}"


@pytest.mark.parametrize("field", ["soft_budget_seconds", "hard_budget_seconds"])
def test_budget_requires_results(field):
    with pytest.raises(ConfigError) as exc:
        references(entry(**{field: 10}))
    assert exc.value.key == f"review.mechanical.0.{field}"


def test_inverted_budget():
    with pytest.raises(ConfigError) as exc:
        references(entry(results="r", soft_budget_seconds=12, hard_budget_seconds=11))
    assert exc.value.key == "review.mechanical.0.hard_budget_seconds"
    references(entry(results="r", soft_budget_seconds=12, hard_budget_seconds=12))


def test_writer_elapsed(monkeypatch):
    times = iter([1.0, 4.0, 9.5])
    captured = []
    monkeypatch.setattr(testreport, "clock", lambda: next(times))
    monkeypatch.setattr(testreport, "LocalFileSystem", lambda: NS(write=lambda path, data: captured.append(data)))
    testreport.pytest_configure(None)
    testreport.pytest_sessionstart(None)
    testreport.pytest_sessionfinish(NS(config=NS(getoption=lambda name: "r")), 0)
    result = testreport.read_results(captured[0].decode())
    assert result.elapsed == 5.5
    assert json.loads(captured[0])["schema_version"] == 3


def test_removed_unit_gate_and_guard():
    with pytest.raises(GateInvalid) as exc:
        parse_gate("[coverage]\ndefault=90\n[unit]\nbudget_seconds=60")
    assert exc.value.key == "unit"
    with testguard._guards():
        with pytest.raises(testguard.UnitIOBlocked):
            testguard.os.system("ignored")
        with pytest.raises(testguard.UnitIOBlocked):
            testguard.socket.getaddrinfo("example.invalid", 80)


def run_check(tmp_path, monkeypatch, box, elapsed, failed, attempt):
    projection = NS(active={}, tests=set(), detected={})
    monkeypatch.setattr(daemon, "storm_producer_for_config", lambda *args, **kwargs: box)
    monkeypatch.setattr(daemon, "flake_detection", lambda **kwargs: NS(quarantine=lambda: projection))

    async def execute(argv, **kwargs):
        outcomes = {"slow": "failed" if failed else "passed"}
        (tmp_path / "results.json").write_text(json.dumps({"schema_version": 3, "elapsed": elapsed, "tests": outcomes, "seconds": {"slow": 3.0}}))
        return (1 if failed else 0), "", ""

    ctx = NS(
        worktree=lambda stem: tmp_path,
        fs=NS(remove=lambda path: path.unlink(missing_ok=True), write=lambda path, data: path.write_bytes(data)),
        config=NS(providers=[]),
        env={},
        exec_=NS(run=execute),
        driver=NS(clock=lambda: datetime(2020, 1, 1), spool=NS(write=lambda *args: None), redactor=NS(scrub=lambda value: value), journal=NS(read=lambda: [])),
    )
    check = entry(results="results.json", soft_budget_seconds=10, hard_budget_seconds=20)
    return asyncio.run(stages._check_host_results(ctx, NS(stem="ticket", stuck_minutes=1), check, 1, attempt, []))


@pytest.mark.parametrize(
    "elapsed,failed,verdict,findings,suggestions", [(10.0, False, "pass", 0, 0), (20.0, False, "pass", 0, 1), (15.0, True, "fail", 1, 0), (21.0, False, "fail", 1, 0), (21.0, True, "fail", 2, 0)]
)
def test_budget_outcomes(tmp_path, monkeypatch, elapsed, failed, verdict, findings, suggestions):
    box = Box(tmp_path / "box", LocalFileSystem())
    report = run_check(tmp_path, monkeypatch, box, elapsed, failed, 1)
    assert report.verdict == verdict
    assert len(report.findings) == findings
    assert len(box.messages()) == suggestions
    if elapsed > 20:
        assert "21.00" in report.findings[-1].message and "20.00" in report.findings[-1].message and "slow" in report.findings[-1].message
        assert report.findings[-1].paved_road
    if failed:
        assert any("failed on rerun" in item.message for item in report.findings)
    if suggestions:
        message = box.messages()[0]
        assert message.message_class == "suggestion"
        assert all(part in message.summary for part in ("20.00", "10.0", "20.0", "slow"))
        run_check(tmp_path, monkeypatch, box, 15.0, False, 2)
        assert len(box.messages()) == 1
