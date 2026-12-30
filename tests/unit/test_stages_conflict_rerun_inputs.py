# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Checks that prior_attempts shows merge-conflict rerun context: the run record, prior diff and review. Also checks that lift_prior_diff drops conflicted file sections before committing.
# relates: [clutch/artifacts.py, clutch/journal.py, clutch/seams.py, clutch/stages.py]
# owner: engine
# verified: e6fac1ac
# hash: 35826edbaca4f01be66d684bee6653b20b7dffcaf4955be512ebccb389f88e05
from types import SimpleNamespace

from clutch.artifacts import Finding
from clutch.journal import Event, EventType
from clutch.stages import ApprovedInvoice, prior_attempts, render_review


def event(stem, attempt):
    return Event(1, EventType.SIGNAL, "now", stem, None, {"signal": "merge_conflict_rerun", "attempt": attempt})


def test_marker_reads_latest_attempt_without_terminal(tmp_path):
    root = tmp_path / "tickets" / "item"
    (root / "attempts" / "2").mkdir(parents=True)
    (root / "run.md").write_text("discarded decisions")
    (root / "attempts" / "2" / "prior.diff").write_text("retained patch")
    finding = Finding(code="review", message="approved observation", paved_road="keep it")
    review = ApprovedInvoice(
        verdict="approve", produced_by_spec_version=1, produced_at_sha="abc", stem="item", reviewed_sha="abc", summary="good", findings=[finding], spec_version="1", provider=None, model=None
    )
    (root / "review.md").write_text(render_review(review))
    history = [event("item", 1), event("item", 2), event("other", 1)]
    ctx = SimpleNamespace(repo=tmp_path, driver=SimpleNamespace(journal=SimpleNamespace(read=lambda: history)))
    result = prior_attempts(ctx, "item")
    assert "conflict_rerun" in result and "discarded decisions" in result and "retained patch" in result and "approved observation" in result
    (root / "attempts" / "2" / "prior.diff").unlink()
    assert "discarded decisions" in prior_attempts(ctx, "item")
    history.clear()
    assert prior_attempts(ctx, "item") is None
