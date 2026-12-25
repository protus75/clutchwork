# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Regression repro script showing whether retro.production_evidence rejects a stored invoice that has unknown future fields at the top level and inside its reports.
# relates: [clutch/journal.py, clutch/retro.py, clutch/stages.py]
# owner: engine
# verified: f73cea35
# hash: db5aa97ee171ba5a1e042728c225c55164cbcb83479b5ad80bff24a9f9fa01cc
import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

from pydantic import ValidationError

from clutch.journal import EventType
from clutch.retro import production_evidence
from clutch.stages import Invoice


def main():
    invoice = Invoice(
        stem="demo",
        produced_at_sha="head",
        produced_by_spec_version=1,
        passed=True,
        changed_files=[],
        inserted_lines=7,
        bypassed=[],
        reports=[{"code": "lint", "verdict": "pass"}],
    ).model_dump()
    invoice["future"] = 1
    invoice["reports"][0]["future"] = 2
    event = SimpleNamespace(
        ticket="demo",
        type=EventType.EFFECT_COMPLETION,
        key="ticket-plane/demo/1/checks",
        body={"result": {"commit": "abc"}},
    )
    window = SimpleNamespace(events=[event], completed_checks={}, check_durations={}, evidence={})
    checkout = SimpleNamespace(
        repo="repo",
        git=SimpleNamespace(_run=AsyncMock(return_value=json.dumps(invoice))),
        config=SimpleNamespace(retro=SimpleNamespace(test_timing=False, coverage=False)),
    )
    try:
        result = asyncio.run(production_evidence(window, checkout))
    except ValidationError as error:
        if {e["loc"] for e in error.errors() if e["type"] == "extra_forbidden"} != {("future",), ("reports", 0, "future")}:
            raise
        print(json.dumps({"regression_result": "defect"}))
        return 1
    if result["check_observations"] != [("demo", "lint", "pass", False)]:
        raise ValueError("missing lint observation")
    print(json.dumps({"regression_result": "pass"}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
