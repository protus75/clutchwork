# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Tests that read_invoice ignores unknown future fields at every nesting level but still rejects corrupt data, that direct Invoice and GateReport construction stays strict, and that the retro, stats, triage and re-entry readers keep known fields.
# relates: [clutch/gates.py, clutch/journal.py, clutch/retro.py, clutch/stages.py, clutch/stats.py, clutch/tickets.py, clutch/triage.py]
# owner: engine
# verified: f73cea35
# hash: c16ee492c2c6424c609e853c622fad92d9f0711693fd242825057d69366a9387
import asyncio
import json
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError

from clutch import retro, stats, triage
from clutch.gates import GateReport
from clutch.journal import EventType
from clutch.stages import Invoice, _prior_findings, read_invoice
from clutch.tickets import CHECKS_FILE, artifact_path


@pytest.fixture
def invoice():
    return Invoice(
        stem="demo",
        produced_at_sha="head",
        produced_by_spec_version=1,
        passed=True,
        changed_files=["a.py"],
        inserted_lines=17,
        bypassed=[],
        reports=[
            {
                "code": "lint",
                "verdict": "pass",
                "timing": dict(seconds=4.5, passed=2, failed=0, skipped=0, slow={"case": 3.0}),
                "coverage": dict(percent=83.0, files={"a.py": 83.0}),
                "bug_evidence": dict(argv=["check"], head_sha="head", base_sha="base", overlay_paths=["a.py"], evidence_paths=["log"]),
            },
            {"code": "types", "verdict": "fail", "findings": [dict(code="types", message="bad annotation", paved_road="fix type")]},
        ],
        seeds=[dict(stem="seed", ticket_sha="blob", verdict="approve", findings=[], mechanical=None)],
        verification=[dict(argv=["run", "tests"], rc=0, tail="done", seconds=120.0)],
    )


@pytest.fixture
def future(invoice):
    data = invoice.model_dump()
    report, failed = data["reports"]
    for model in (data, report, failed, failed["findings"][0], report["timing"], report["coverage"], report["bug_evidence"], data["seeds"][0], data["verification"][0]):
        model["future"] = 42
    return json.dumps(data)


def test_preserve_known_fields(invoice, future):
    # Reject shallow filtering or dropping populated nested records.
    assert read_invoice(future) == invoice


@pytest.mark.parametrize("change, error", [("json", "json_invalid"), ("stem", "missing"), ("lines", "int_type")])
def test_corruption(invoice, change, error):
    data = invoice.model_dump()
    if change == "stem":
        del data["stem"]
    if change == "lines":
        data["inserted_lines"] = "17"
    # Reject fallback parsing, defaulting a missing stem or coercing numeric strings.
    with pytest.raises(ValidationError, match=error):
        read_invoice("{" if change == "json" else json.dumps(data))


@pytest.mark.parametrize("writer", ["invoice", "report", "json"])
def test_strict_writes(invoice, writer):
    data = invoice.model_dump()
    # Reject relaxing any direct validation entry point.
    with pytest.raises(ValidationError, match="extra_forbidden"):
        if writer == "invoice":
            Invoice(**data, typo=True)
        elif writer == "report":
            GateReport(**data["reports"][0], typo=True)
        else:
            Invoice.model_validate_json(json.dumps(dict(data, typo=True)))


def test_readers(tmp_path, future, invoice):
    now = datetime(2026, 1, 2, tzinfo=UTC)
    commit = "a" * 40
    check = SimpleNamespace(ticket="demo", type=EventType.EFFECT_COMPLETION, key="ticket-plane/demo/1/checks", ts=now.isoformat(), body={"result": {"commit": commit}})
    checkout = SimpleNamespace(
        repo=tmp_path,
        git=SimpleNamespace(_run=AsyncMock(return_value=future), merge_base=AsyncMock(return_value=commit)),
        config=SimpleNamespace(state_dir=tmp_path, retro=SimpleNamespace(test_timing=False, coverage=False)),
        fs=SimpleNamespace(read_bytes=lambda path: b""),
    )
    window = SimpleNamespace(events=[check], completed_checks={}, check_durations={}, evidence={})
    evidence = asyncio.run(retro.production_evidence(window, checkout))
    # Reject omitting failed observations.
    assert evidence["check_observations"] == [("demo", "lint", "pass", False), ("demo", "types", "fail", False)]
    projection = asyncio.run(stats.collect_stats(checkout, [check], now, "1d"))
    # Reject losing command timing or reporting seconds as minutes.
    assert projection["verification"]["run tests"]["p50"] == 2.0
    admission = SimpleNamespace(ticket="demo", type=check.type, key="merge/demo/1", body={"result": {"commit": "b" * 40}})
    candidate = dict(ticket="demo", reviewed_sha="head", commit="b" * 40)
    # Reject including failed gates in admitted surfaces.
    assert asyncio.run(triage._passed_surfaces(checkout, candidate, [check, admission])) == ["lint"]
    path = tmp_path / artifact_path("demo", CHECKS_FILE)
    path.parent.mkdir(parents=True)
    path.write_text(future)
    # Reject losing the failed gate's finding during re-entry.
    assert _prior_findings(checkout, "demo", "check") == invoice.reports[1].findings
