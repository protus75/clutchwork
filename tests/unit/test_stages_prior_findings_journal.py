"""Retry findings belong to the terminal attempt's journal records."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Checks that retry prompts take prior check and review findings from the terminal attempt's journal records, not from stale ticket files, and skip records from other tickets or attempts.
# relates: [clutch/artifacts.py, clutch/journal.py, clutch/stages.py]
# owner: engine
# verified: ee42a666
# hash: dd33f183b12bd181e2452678e6c09728fbcf485e347684f64f95879100ecaf61

from types import SimpleNamespace

import pytest

from clutch.artifacts import Finding
from clutch.journal import Event, EventType
from clutch.stages import Invoice, SnagList, _prior_findings, prior_attempts, render_review


def record(stage, code, stem="demo", attempt=1):
    common = dict(stem=stem, produced_at_sha="head", produced_by_spec_version=1)
    finding = Finding(code=code, message="wrong file", paved_road="move it")
    if stage == "check":
        artifact = Invoice(
            **common,
            passed=False,
            changed_files=["other.py"],
            inserted_lines=1,
            bypassed=[],
            reports=[
                dict(code="lint", verdict="pass", findings=[finding.model_copy(update={"code": "advisory"})]),
                dict(code="scope", verdict="fail", findings=[finding]),
            ],
        )
        body = dict(signal="check_invoice", attempt=attempt, invoice=artifact.model_dump(mode="json"))
    else:
        artifact = SnagList(**common, reviewed_sha="head", summary="fix", findings=[finding], spec_version="1", provider=None, model=None, verdict="snag")
        body = dict(signal="review_record", attempt=attempt, review=artifact.model_dump(mode="json"))
    return Event(1, EventType.SIGNAL, "now", stem, None, body), artifact


@pytest.mark.parametrize("stage,code", [("check", "scope_fence"), ("review", "wrong_path")])
@pytest.mark.parametrize("stale_file", [False, True])
def test_retry_findings(tmp_path, stage, code, stale_file):
    if stale_file:
        root = tmp_path / "tickets" / "demo"
        root.mkdir(parents=True)
        _, stale = record(stage, "stale")
        if stage == "check":
            (root / "checks.json").write_text(stale.model_dump_json())
        else:
            (root / "review.md").write_text(render_review(stale))
    terminal = Event(1, EventType.STATE_TRANSITION, "now", "demo", None, dict(to="gate_failed", stage=stage))
    history = [terminal, record(stage, code)[0], terminal]
    ctx = SimpleNamespace(repo=tmp_path, config=SimpleNamespace(state_dir=tmp_path), driver=SimpleNamespace(journal=SimpleNamespace(read=lambda: history)))

    # Reject file reads, the missing-record fallback, and inclusion of passing reports.
    assert prior_attempts(ctx, "demo").split("\n\n", 2)[2] == f"- [{code}] -:- wrong file (do instead: move it)"


@pytest.mark.parametrize("stem,attempt", [("other", 1), ("demo", 0)])
def test_unrelated_record_is_missing(stem, attempt):
    event, _ = record("check", "unrelated", stem, attempt)
    # Reject matching by attempt alone or by ticket alone.
    assert _prior_findings([event], "demo", "check", 1) == []
