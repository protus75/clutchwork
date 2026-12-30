"""Worktree evidence remains sufficient without ticket-plane commits."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Checks that the ticket-plane lift helpers are gone and that worktree outbox evidence is enough on its own: write_squash admits a registered report without a lift commit, served_review rejects tampered reviews, and the Check gates pass without clutch files or markers.
# relates: [clutch/artifacts.py, clutch/gates.py, clutch/journal.py, clutch/merge.py, clutch/stages.py, eval/harness.py, tests/fakes.py, tests/git_fake.py]
# owner: engine
# verified: 2fe59341
# hash: 874f5e66a583e8d1556f2ccaabbfab5ef16a26d599861731909984dbad141ea4

from types import SimpleNamespace

import pytest

from clutch import gates, merge, observe, stages, status
from clutch.artifacts import REVIEW_BASELINE_REPORT, ReviewBaselineReport, ReviewVerdict
from clutch.help import TOPICS
from clutch.journal import EventType
from eval.harness import score
from tests.fakes import FakeJournal
from tests.git_fake import GitFake


def test_stages_and_merge_lift_symbols_removed():
    for name in ("lift_outbox", "lift_prior_diff", "_lift_files", "_lift_decision"):
        assert not hasattr(stages, name)
    assert not hasattr(merge, "lifted_report_paths")


def report_bytes():
    surface = dict(spec_major=1, rows={tier: dict(provider="test", model="reviewer") for tier in ("low", "medium", "high", "max")})
    body = dict(
        signal="review_baseline",
        verdict="NO_GO",
        identity=dict(review=surface, author=surface),
        exercised=dict(surface="review", tier="high", effort="high", spec_version="1.0"),
        fixture_authors=[],
        scores=score([]),
    )
    signal = dict(v=1, type="signal", ts="2026-01-01T00:00:00+00:00", ticket=None, key=None, body=body)
    return ReviewBaselineReport(schema_version=1, complete=False, cap_usd=5.0, spent_usd=0.0, results=[], scores=score([]), author_graph=None, verdict_signal=signal).model_dump_json()


@pytest.mark.asyncio
async def test_write_squash_empty_diff_admits_worktree_report_without_lift(tmp_path, monkeypatch):
    async def run(action, **kwargs):
        return await action()

    async def refresh(ctx):
        pass

    monkeypatch.setattr(merge, "refresh_index", refresh)
    driver = SimpleNamespace(journal=FakeJournal(), effects=SimpleNamespace(run=run))
    ticket = SimpleNamespace(stem="demo", frontmatter=SimpleNamespace(source="human"))
    work = tmp_path / "work"
    outbox = work / "tickets/demo"
    outbox.mkdir(parents=True)
    report = outbox / REVIEW_BASELINE_REPORT
    for name in ("run.md", "checks.json"):
        (outbox / name).write_text(report_bytes())
    ctx = SimpleNamespace(repo=tmp_path, worktree=lambda _: work, driver=driver, git=GitFake(rev_parse="base"))

    async def admit():
        return await merge.write_squash(ctx, ticket, "reviewed", attempt=3)

    # Ordinary stage records cannot stand in for a registered report, even with valid bytes.
    road = "report admission requires a schema-valid registered report in the worktree outbox"
    with pytest.raises(ValueError, match=road):
        await admit()
    for invalid in ("{", "{}"):
        report.write_text(invalid)
        with pytest.raises(ValueError, match=road) as refused:
            await admit()
        assert isinstance(refused.value.__cause__, stages.ArtifactInvalid)
    report.write_text(report_bytes())
    ctx.git = GitFake(status_porcelain="?? app.py\0", rev_parse="base")
    with pytest.raises(ValueError, match=road):
        await admit()
    ctx.git = GitFake(status_porcelain="?? tickets/demo/review-baseline-report.json\0", rev_parse="base")
    admission = await admit()
    # Reject both a squash and an extra outbox commit.
    assert (admission.commit, admission.produced_at_sha) == (None, "base")
    assert [name for name, *_ in ctx.git.calls] == ["diff_names", "status_porcelain", "rev_parse"]


@pytest.mark.asyncio
async def test_served_review_reads_worktree_outbox_and_rejects_tampered_review(tmp_path):
    journal = FakeJournal()
    ctx = SimpleNamespace(repo=tmp_path, worktree=lambda _: tmp_path / "work", driver=SimpleNamespace(journal=journal))
    pair = dict(provider="test", model="reviewer")
    verdict = ReviewVerdict(verdict="approve", summary="ready", findings=[])
    review = stages.ApprovedInvoice(stem="demo", reviewed_sha="head", produced_at_sha="head", produced_by_spec_version=1, spec_version="1.0", **verdict.model_dump(), **pair)
    path = ctx.worktree("demo") / "tickets/demo/review.md"
    path.parent.mkdir(parents=True)
    path.write_text(stages.render_review(review))

    async def served():
        return await stages.served_review(ctx, "demo", 3, "head")

    # The file alone cannot establish the served pair.
    assert await served() == (None, None)
    journal.append(EventType.EFFECT_COMPLETION, dict(result=dict(text=verdict.model_dump_json(), **pair), cost=pair), ticket="demo", key="llm/demo/3/review/3/1")
    assert await served() == ("test", "reviewer")
    for field in ("summary", "model"):
        path.write_text(stages.render_review(review.model_copy(update={field: "changed"})))
        assert await served() == (None, None)
    path.write_text(stages.render_review(review).replace("ready", "changed", 1))
    assert await served() == (None, None)
    path.unlink()
    assert await served() == (None, None)


def test_check_gates_pass_without_clutch_files_or_markers(tmp_path):
    record = "".join(f"## {name}\n{'ok' if name == 'Outcome' else 'none'}\n" for name in stages.RUN_RECORD_SECTIONS)
    evidence = stages.Evidence(stem="demo", head_sha="a" * 40, claimed="ok", scope_fence=["app.py"], changed_files=["app.py"], inserted_lines=1, verification=[], run_record=record)
    result = gates.run_gates(stages.CHECK_GATES, evidence, tmp_path)
    # Even a soft marker requirement would leave a finding.
    assert result.passed is True and result.findings == []
    missing = gates.run_gates(stages.CHECK_GATES, evidence.model_copy(update={"run_record": None}), tmp_path)
    assert missing.passed is False


@pytest.mark.parametrize("present", [True, False])
def test_observe_step_path_uses_ticket_md_not_outbox_files(tmp_path, monkeypatch, present):
    directory = tmp_path / "tickets/demo"
    directory.mkdir(parents=True)
    for name in ("run.md", "checks.json", "review.md", "diagnosis.json"):
        (directory / name).touch()
    if present:
        (directory / "ticket.md").touch()
    ctx = observe.Context(tmp_path, tmp_path / "state", tmp_path / "config", None, None, None)
    surfaces = ("implement", "check", "review", "diagnose")
    log = [{"event": "stage_start", "ts": "2026-01-01T00:00:00+00:00", "stem": "demo", "surface": surface} for surface in surfaces]
    recent_steps = observe.recent_steps
    monkeypatch.setattr(observe, "recent_steps", lambda *args: recent_steps(ctx.state, log, None))
    monkeypatch.setattr(observe, "help_payload", lambda: ({key: {"what": key, "text": key} for key in TOPICS}, []))
    monkeypatch.setattr(observe, "journal_facts", lambda state, history: status.admission_facts(history))
    monkeypatch.setattr(observe, "load_tickets", lambda *args: ({}, {}))
    monkeypatch.setattr(observe, "committed_ticket_shas", lambda ctx: {})
    monkeypatch.setattr(observe, "ticket_menu_inputs", lambda *args: ({}, set(), set()))
    monkeypatch.setattr(observe, "commits", lambda ctx: {})
    monkeypatch.setattr(observe, "load_config", lambda *args, **kwargs: None)
    monkeypatch.setattr(observe, "prompt_pick", lambda *args: {})

    steps = observe.snapshot(ctx)["steps"]
    expected = "tickets/demo/ticket.md" if present else None
    assert {step["kind"]: step["path"] for step in steps} == {f"{surface}_start": expected for surface in surfaces}
