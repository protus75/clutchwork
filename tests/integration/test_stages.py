"""Implement -> Check -> Review stage transitions with the scripted fake (CLUTCH_PLAN.md sections 4, 5, 19.P1)."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Tests Implement -> Check -> Review stage transitions with the scripted fake LLM, including gates, outbox lifts, base-red verification and registered report artifacts
# relates: [clutch/artifacts.py, clutch/box.py, clutch/config.py, clutch/driver.py, clutch/git.py, clutch/journal.py, clutch/llm.py]
# owner: clutch/stages.py
# verified: ee42a666
# hash: 9c8402799fa0e1a61bac36766cad7fcd90f4c02a53f0cf526c6d8aea6e89e421

import asyncio
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from clutch import stages
from clutch.artifacts import Artifact, NonBlank
from clutch.box import BOX_DIR, Box
from clutch.config import load_config
from clutch.driver import Driver
from clutch.git import Git
from clutch.journal import Event, EventType, Journal
from clutch.llm import FakeLLM, LLMRequest
from clutch.seams import LocalFileSystem, SubprocessExec
from clutch.specs import load_spec
from clutch.stages import (
    ApprovedInvoice,
    DiffBudgetGate,
    Evidence,
    Invoice,
    PackingSlip,
    RunRecordGate,
    ScopeFenceGate,
    SnagList,
    StageContext,
    _prior_findings,
    read_review,
    run_stages,
)
from clutch.tickets import TicketInvalid, validate_ticket
from tests.config_fixture import build_config
from tests.spool_captures import list_captures, read_capture
from tests.stages_helpers import (
    CONFIG,
    SAMPLE_REPORT,
    SECRET,
    SNAG,
    SPECS,
    STEM,
    TICKET,
    SampleReport,
    _report_bytes,
    agent,
    author,
    evidence,
    git,
    implement_reply,
    repo,
    report_context,
    run,
    verdict,
)

pytestmark = pytest.mark.disk_io_skip


@pytest.fixture(autouse=True)
def register_sample_report(monkeypatch):
    monkeypatch.setitem(stages.KNOWN_ARTIFACTS, SAMPLE_REPORT, SampleReport)


def test_retro_driver_access_is_public_and_read_only(repo):
    from clutch import runner
    from clutch.retro import Retro, RetroConstructionError
    from tests.drain_helpers import pause_checkout

    checkout = pause_checkout(repo)
    writer = runner.bind(checkout, FakeLLM([]))
    driver = writer.stages.driver
    assert Retro(checkout, writer).driver() is driver
    with pytest.raises(AttributeError):
        writer.stages.driver = None
    with pytest.raises(AttributeError):
        del writer.stages.driver
    with pytest.raises(RetroConstructionError, match="construct the pipeline with its shared Driver.*Pipeline.stages.driver"):
        Retro(checkout, SimpleNamespace()).driver()


def subjects(repo: Path) -> list[str]:
    return git(repo, "log", "--format=%s", "main").splitlines()[::-1]


def outcomes(result) -> dict[str, str]:
    return {name: r.outcome for name, r in result.results.items()}


def _report_ticket(monkeypatch, verification: str) -> None:
    monkeypatch.setattr(__import__("tests.stages_helpers", fromlist=["TICKET"]), "TICKET", TICKET.replace("env\n", verification + "\n"))


def _write_outbox_report(path: str, body: str):
    def act(req: LLMRequest) -> str:
        assert req.worktree is not None
        (req.worktree / "clutch/thing.py").write_text("ok\n")
        git(req.worktree, "add", "clutch/thing.py")
        git(req.worktree, "commit", "-m", "work")
        target = req.worktree / "tickets" / STEM / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body)
        return implement_reply()

    return act


def test_verification_report_stays_in_worktree(repo, monkeypatch):
    (repo / "source.json").write_text(_report_bytes())
    git(repo, "add", "source.json")
    git(repo, "commit", "-m", "source")
    _report_ticket(monkeypatch, f"cp source.json tickets/{STEM}/{SAMPLE_REPORT}")
    result, _, _ = run(repo, [agent({"clutch/thing.py": "ok\n"}), verdict()])
    assert outcomes(result)["check"] == "ok"
    assert (load_config(None, cwd=repo).worktree_root / STEM / "tickets" / STEM / SAMPLE_REPORT).read_text() == _report_bytes()
    assert not (repo / "tickets" / STEM / SAMPLE_REPORT).exists()


def test_invalid_report_fails_check_without_lifting_checks_or_report(repo, monkeypatch):
    (repo / "source.json").write_text('{"invalid":true}')
    git(repo, "add", "source.json")
    git(repo, "commit", "-m", "source")
    _report_ticket(monkeypatch, f"cp source.json tickets/{STEM}/{SAMPLE_REPORT}")
    result, _, _ = run(repo, [agent({"clutch/thing.py": "ok\n"})])
    assert outcomes(result)["check"] == "gate_failed"
    assert [f.code for f in result.last[1].findings] == ["verification"]
    assert not (repo / "tickets" / STEM / "checks.json").exists()
    assert not (repo / "tickets" / STEM / SAMPLE_REPORT).exists()
    assert f"clutch({STEM}): checks" not in subjects(repo)


@pytest.mark.parametrize("path", [SAMPLE_REPORT, f"x/{SAMPLE_REPORT}"])
@pytest.mark.parametrize("body", [_report_bytes(), '{"invalid":true}'])
def test_implement_report_is_not_lifted_and_stale_report_is_purged(repo, path, body):
    result, _, config = run(repo, [_write_outbox_report(path, body), verdict()])
    assert outcomes(result)["check"] == "ok"
    assert not list((repo / "tickets" / STEM).rglob(SAMPLE_REPORT))
    assert not list((config.worktree_root / STEM / "tickets" / STEM).rglob(SAMPLE_REPORT))


@pytest.mark.parametrize("flag", ["--out", "--out="])
def test_named_missing_report_fails_even_when_other_commands_pass(repo, monkeypatch, flag):
    target = f"tickets/{STEM}/{SAMPLE_REPORT}"
    command = f"true {flag} {target}" if flag == "--out" else f"true {flag}{target}"
    _report_ticket(monkeypatch, command)
    result, _, _ = run(repo, [agent({"clutch/thing.py": "ok\n"})])
    assert outcomes(result)["check"] == "gate_failed"
    assert [f.code for f in result.last[1].findings] == ["verification"]


# --- transitions --------------------------------------------------------------------------------


def test_implement_check_review_all_ok_with_artifacts_and_provenance(repo):
    result, llm, config = run(repo, [agent({"clutch/thing.py": "ok\n"}), verdict()])

    assert outcomes(result) == {"implement": "ok", "check": "ok", "review": "ok"}
    head = git(repo, "rev-parse", STEM).strip()
    slip, invoice, review = (r.artifact for r in result.results.values())
    assert isinstance(slip, PackingSlip) and slip.produced_at_sha == head and slip.produced_by_spec_version == 2
    assert isinstance(invoice, Invoice) and invoice.passed and invoice.changed_files == ["clutch/thing.py"]
    assert invoice.produced_at_sha == head
    assert isinstance(review, ApprovedInvoice) and review.reviewed_sha == head and review.spec_version == "1.9"
    assert (review.provider, review.model) == ("fake", "fake")

    assert not set(subjects(repo)).intersection(f"clutch({STEM}): {kind}" for kind in ("run-record", "checks", "review"))
    outbox = config.worktree_root / STEM / "tickets" / STEM
    assert read_review((outbox / "review.md").read_text()) == review
    assert Invoice.model_validate_json((outbox / "checks.json").read_text()) == invoice
    run_md = (outbox / "run.md").read_text()
    version = load_spec((SPECS / "implement.md").read_text()).meta.version
    assert "## Outcome\n\nok\n" in run_md and f"- provider: fake\n- model: fake\n- spec: implement {version}" in run_md
    assert git(repo, "diff", "--name-only", f"main...{STEM}").split() == ["clutch/thing.py"]
    assert sorted(p.name for p in (repo / "tickets" / STEM).iterdir()) == ["ticket.md"]

    implement_req, review_req = llm.requests
    assert implement_req.surface == "implement" and implement_req.worktree == config.worktree_root / STEM
    assert "### clutch/thing.py" in implement_req.rendered
    assert review_req.surface == "review" and review_req.worktree is None  # read-only surface
    assert "+ok" in review_req.rendered  # the reviewer sees `git diff main...<stem>`


def test_non_seeding_ticket_ignores_an_untracked_foreign_ticket(repo):
    def act(req: LLMRequest) -> str:
        assert req.worktree is not None
        (req.worktree / "clutch/thing.py").write_text("ok\n")
        git(req.worktree, "add", "clutch/thing.py")
        git(req.worktree, "commit", "-m", "work")
        foreign = req.worktree / "tickets" / "foreign-seed" / "ticket.md"
        foreign.parent.mkdir(parents=True)
        foreign.write_text("untracked seed\n")
        return implement_reply()

    result, llm, _ = run(repo, [act, verdict()])

    assert outcomes(result) == {"implement": "ok", "check": "ok", "review": "ok"}
    assert result.results["check"].artifact.seeds == []
    assert all(req.surface != "requisition_review" for req in llm.requests)
    assert not (repo / "tickets" / "foreign-seed" / "ticket.md").exists()
    assert f"clutch({STEM}): seeds" not in subjects(repo)


def test_old_checks_json_with_seed_reviews_still_parses(repo):
    run(repo, [agent({"clutch/thing.py": "ok\n"}), verdict()])
    old = json.loads((load_config(None, cwd=repo).worktree_root / STEM / "tickets" / STEM / "checks.json").read_text())
    old["seeds"] = [{"stem": "phase-seed", "ticket_sha": "abc123", "verdict": "snag", "findings": [], "mechanical": "ticket lint failed"}]

    parsed = Invoice.model_validate_json(json.dumps(old))

    # Removing the historical field or rejecting its review schema must fail this parse.
    assert len(parsed.seeds) == 1
    assert parsed.seeds[0].model_dump() == old["seeds"][0]


def test_old_checks_json_without_seeds_still_parses(repo):
    result, _, _ = run(repo, [agent({"clutch/thing.py": "ok\n"}), verdict()])
    old = json.loads((load_config(None, cwd=repo).worktree_root / STEM / "tickets" / STEM / "checks.json").read_text())
    del old["seeds"]

    parsed = Invoice.model_validate(old)

    assert parsed.seeds == [] and parsed.passed == result.results["check"].artifact.passed


def test_old_checks_json_without_verification_still_feeds_prior_findings(repo):
    (repo / "clutch" / "thing.py").write_text("ok base\n")
    git(repo, "commit", "-am", "green base")
    result, _, _ = run(repo, [agent({"clutch/thing.py": "nope\n"})])
    path = load_config(None, cwd=repo).worktree_root / STEM / "tickets" / STEM / "checks.json"
    old = json.loads(path.read_text())
    del old["verification"]
    path.write_text(json.dumps(old))

    assert Invoice.model_validate_json(path.read_text()).verification == []
    check = Event(1, EventType.SIGNAL, "now", STEM, None, {"signal": "check_invoice", "attempt": 0, "invoice": old})
    assert [f.code for f in _prior_findings([check], STEM, "check", 0)] == ["verification"]


def test_premise_failed_stops_after_implement_with_its_run_record(repo):
    finding = {"code": "premise", "path": f"tickets/{STEM}/ticket.md", "line": None, "message": "contradicts X", "paved_road": "drop X"}
    act = lambda req: implement_reply("premise_failed", [finding])  # noqa: E731
    result, llm, _ = run(repo, [act])

    assert outcomes(result) == {"implement": "premise_failed"}
    assert [f.message for f in result.last[1].findings] == ["contradicts X"]
    assert "## Outcome\n\npremise_failed\n" in (load_config(None, cwd=repo).worktree_root / STEM / "tickets" / STEM / "run.md").read_text()
    assert len(llm.requests) == 1


def test_pathless_premise_reprompts_implement(repo):
    finding = {"code": "premise", "path": None, "message": "unfinished", "paved_road": "finish"}
    result, llm, _ = run(repo, [implement_reply("premise_failed", [finding]), agent({"clutch/thing.py": "ok\n"}), verdict()])

    requests = [request for request in llm.requests if request.surface == "implement"]
    assert len(requests) == 2
    assert "implement the ticket" in requests[1].rendered.split("<<clutch-data:begin retry_findings>>", 1)[1].split("<<clutch-data:end retry_findings>>", 1)[0]
    assert outcomes(result)["implement"] == "ok"


def test_check_fails_closed_on_an_out_of_fence_edit_and_never_reaches_review(repo):
    result, llm, _ = run(repo, [agent({"clutch/thing.py": "ok\n", "clutch/other.py": "x\n"})])

    assert outcomes(result) == {"implement": "ok", "check": "gate_failed"}
    assert [(f.code, f.path) for f in result.last[1].findings] == [("scope_fence", "clutch/other.py")]
    assert not result.last[1].artifact.passed
    assert json.loads((load_config(None, cwd=repo).worktree_root / STEM / "tickets" / STEM / "checks.json").read_text())["passed"] is False
    assert len(llm.requests) == 1  # review never called


def test_gate_bypass_demotes_its_code_to_soft(repo):
    bypass = "gate_bypass:\n  - {code: scope_fence, reason: generated sibling}\n"
    result, _, _ = run(repo, [agent({"clutch/thing.py": "ok\n", "clutch/other.py": "x\n"}), verdict()], bypass)

    assert outcomes(result) == {"implement": "ok", "check": "ok", "review": "ok"}
    invoice = result.results["check"].artifact
    assert invoice.bypassed == ["scope_fence"]
    assert [f.code for f in result.results["check"].findings] == ["scope_fence"]  # still reported, soft


def test_red_verification_fails_check(repo):
    (repo / "clutch" / "thing.py").write_text("ok base\n")
    git(repo, "commit", "-am", "green base")
    result, _, config = run(repo, [agent({"clutch/thing.py": "nope\n"})])

    assert outcomes(result) == {"implement": "ok", "check": "gate_failed"}
    assert [f.code for f in result.last[1].findings] == ["verification"]
    assert "grep -q ok clutch/thing.py" in result.last[1].findings[0].message
    assert Box(config.state_dir / BOX_DIR, LocalFileSystem()).messages() == []
    assert not (config.worktree_root / ".base" / STEM).exists()


def test_base_red_command_is_recorded_and_filed_without_failing_check(repo, monkeypatch):
    _report_ticket(monkeypatch, "test -f clutch/thing.py")
    result, _, config = run(repo, [agent({"clutch/thing.py": "changed\n"}), verdict()])

    assert outcomes(result)["check"] == "ok"
    invoice = Invoice.model_validate_json((load_config(None, cwd=repo).worktree_root / STEM / "tickets" / STEM / "checks.json").read_text())
    assert len(invoice.verification) == 2
    assert invoice.verification[0].base_red is True and invoice.verification[0].rc == 1
    assert invoice.verification[1].base_red is False and invoice.verification[1].rc == 0
    messages = Box(config.state_dir / BOX_DIR, LocalFileSystem()).messages()
    assert len(messages) == 1
    assert (messages[0].message_class, messages[0].outcome, messages[0].origin) == ("failure_report", "base_red", STEM)
    assert "grep -q ok clutch/thing.py" in messages[0].summary
    assert "check/verify-01-base.txt" in [name for _, name in list_captures(config.state_dir, STEM, result.attempt)]
    assert not (config.worktree_root / ".base" / STEM).exists()


def test_red_command_naming_a_branch_added_file_is_not_base_red(repo, monkeypatch):
    _report_ticket(monkeypatch, "grep -q ok clutch/added.py")
    result, _, config = run(repo, [agent({"clutch/thing.py": "ok\n", "clutch/added.py": "no\n"})])

    assert outcomes(result)["check"] == "gate_failed"
    assert any(f.code == "verification" and "grep -q ok clutch/added.py" in f.message for f in result.last[1].findings)
    invoice = Invoice.model_validate_json((load_config(None, cwd=repo).worktree_root / STEM / "tickets" / STEM / "checks.json").read_text())
    assert invoice.verification[1].base_red is False and invoice.verification[1].rc == 1
    assert invoice.verification[0].rc == 0
    assert Box(config.state_dir / BOX_DIR, LocalFileSystem()).messages() == []


def test_empty_diff_claimed_ok_fails_verification(repo):
    (repo / "clutch" / "thing.py").write_text("ok\n")
    git(repo, "commit", "-am", "green base")
    result, _, _ = run(repo, [agent({})])

    assert outcomes(result) == {"implement": "ok", "check": "gate_failed"}
    assert [f.message for f in result.last[1].findings] == ["the branch carries no committed change"]


def test_already_satisfied_is_proven_by_green_verification_and_skips_review(repo):
    (repo / "clutch" / "thing.py").write_text("ok\n")
    git(repo, "commit", "-am", "already there")
    result, llm, _ = run(repo, [agent({}, outcome="already_satisfied")])

    assert outcomes(result) == {"implement": "ok", "check": "already_satisfied"}
    assert result.results["implement"].artifact.outcome == "already_satisfied"
    assert len(llm.requests) == 1


def test_review_snag_is_gate_failed_with_a_snag_list(repo):
    result, _, _ = run(repo, [agent({"clutch/thing.py": "ok\n"}), verdict("snag", [SNAG])])

    assert outcomes(result) == {"implement": "ok", "check": "ok", "review": "gate_failed"}
    assert [f.message for f in result.last[1].findings] == ["wrong word"]
    pinned = read_review((load_config(None, cwd=repo).worktree_root / STEM / "tickets" / STEM / "review.md").read_text())
    assert isinstance(pinned, SnagList) and pinned.reviewed_sha == git(repo, "rev-parse", STEM).strip()


def test_invalid_review_reply_is_reprompted_with_its_validation_finding(repo):
    result, llm, _ = run(repo, [agent({"clutch/thing.py": "ok\n"}), verdict("approve", [SNAG]), verdict()])

    assert outcomes(result)["review"] == "ok"
    assert "approve carries an empty findings list" in llm.requests[2].rendered


def test_verification_children_never_inherit_a_provider_key(repo):
    result, _, config = run(repo, [agent({"clutch/thing.py": "ok\n"}), verdict()])

    spool = read_capture(config.state_dir, STEM, result.attempt, "check/verify-02.txt").decode()
    assert f"PATH={Path(sys.executable).parent}{os.pathsep}/usr/bin:/bin" in spool and "FAKE_KEY" not in spool and SECRET not in spool


def test_a_fresh_run_tears_down_the_prior_worktree_and_branch(repo):
    stale = load_config(None, cwd=repo).worktree_root / STEM
    git(repo, "worktree", "add", "-b", STEM, str(stale), "main")
    (stale / "clutch" / "thing.py").write_text("stale\n")
    git(stale, "commit", "-am", "stale")

    result, _, _ = run(repo, [agent({"clutch/thing.py": "ok\n"}), verdict()])

    assert outcomes(result)["review"] == "ok"
    assert "stale" not in git(repo, "log", "--format=%s", STEM)


# --- gates --------------------------------------------------------------------------------------


def test_diff_budget_caps_inserted_lines(tmp_path):
    gate = DiffBudgetGate()
    many_files = evidence(changed_files=[f"clutch/{n}.py" for n in range(31)], inserted_lines=10)
    assert gate.check(many_files, tmp_path).verdict == "pass"
    report = gate.check(evidence(inserted_lines=1_501), tmp_path)
    assert report.verdict == "fail"
    assert report.findings[0].message == "diff is 1501 inserted lines, over the budget of 1500 lines"
    assert "split the ticket" in report.findings[0].paved_road


def test_run_record_gate_requires_every_section_and_a_closed_outcome(tmp_path):
    gate = RunRecordGate()
    assert gate.check(evidence(), tmp_path).findings[0].message == "run.md is missing"
    bad = "## Outcome\n\nshipped\n\n## Dead ends\n\nnone\n"
    messages = [f.message for f in gate.check(evidence(run_record=bad), tmp_path).findings]
    assert len(messages) == 2 and "'shipped' is not an outcome" in messages[1]


def test_gather_safety_evidence_runs_no_verification(repo, monkeypatch):
    from clutch import stages
    from tests.config_helpers import context

    author(repo)
    ctx = context(repo, [])
    ticket = validate_ticket(STEM, (repo / "tickets" / STEM / "ticket.md").read_text(), repo)

    async def scenario():
        await ctx.git.worktree_add(repo, ctx.worktree(STEM), STEM, "main")
        ctx.fs.write(ctx.worktree(STEM) / "tickets" / STEM / "run.md", b"worktree run record")
        (ctx.worktree(STEM) / "clutch/thing.py").write_text("ok\n")
        await ctx.git.add(ctx.worktree(STEM), ["clutch/thing.py"])
        await ctx.git.commit(ctx.worktree(STEM), "work")
        original = ctx.exec_.run
        calls = []

        async def recording(argv, **kw):
            calls.append((argv, kw))
            return await original(argv, **kw)

        monkeypatch.setattr(ctx.exec_, "run", recording)
        safety = await stages.gather_safety_evidence(ctx, ticket, "ok")
        assert safety.verification == []
        assert safety.run_record == "worktree run record" and safety.inserted_lines > 0
        assert all(argv[0] == "git" and "worktree" not in argv for argv, _ in calls)
        full = await stages.gather_evidence(ctx, ticket, "ok", attempt=0)
        assert full.model_copy(update={"verification": []}) == safety
        assert len(full.verification) == len(ticket.verification)

    asyncio.run(scenario())


def test_base_worktree_clears_a_stale_worktree(repo):
    from clutch import stages
    from tests.config_helpers import context

    ctx = context(repo, [])

    async def scenario():
        first_sha = await ctx.git.rev_parse(repo, "HEAD")
        path = ctx.config.worktree_root / ".base" / STEM
        path.parent.mkdir(parents=True, exist_ok=True)
        await ctx.git.worktree_add_detached(repo, path, first_sha)
        (path / "stale.txt").write_text("stale\n")
        (repo / "clutch/thing.py").write_text("second commit\n")
        await ctx.git.add(repo, ["clutch/thing.py"])
        await ctx.git.commit(repo, "second commit")
        second_sha = await ctx.git.rev_parse(repo, "HEAD")
        result = await stages._base_worktree(ctx, ".base", STEM, second_sha)
        try:
            assert result == path
            assert not (result / "stale.txt").exists()
            assert await ctx.git.rev_parse(result, "HEAD") == second_sha
        finally:
            await ctx.git.worktree_remove(repo, path)

    asyncio.run(scenario())


def test_full_gather_evidence_reuses_safety_gatherer(repo, monkeypatch):
    from clutch import stages
    from tests.config_helpers import context

    author(repo)
    ctx = context(repo, [])
    ticket = validate_ticket(STEM, (repo / "tickets" / STEM / "ticket.md").read_text(), repo)
    original = stages.gather_safety_evidence
    gathered = []

    async def recording(*args):
        evidence = await original(*args)
        gathered.append(evidence)
        return evidence

    monkeypatch.setattr(stages, "gather_safety_evidence", recording)

    async def scenario():
        await ctx.git.worktree_add(repo, ctx.worktree(STEM), STEM, "main")
        (ctx.worktree(STEM) / "clutch/thing.py").write_text("changed\n")
        await ctx.git.add(ctx.worktree(STEM), ["clutch/thing.py"])
        await ctx.git.commit(ctx.worktree(STEM), "work")
        result = await stages.gather_evidence(ctx, ticket, "ok", attempt=4)
        assert len(gathered) == 1
        assert gathered[0] == result.model_copy(update={"verification": []})
        assert result.verification[0].base_red
        assert result.verification[1].rc == 0
        assert "check/verify-01-base.txt" in [name for _, name in list_captures(ctx.config.state_dir, STEM, 4)]
        assert not (ctx.config.worktree_root / ".base" / STEM).exists()

    asyncio.run(scenario())


@pytest.mark.asyncio
@pytest.mark.parametrize("nested", [False, True])
async def test_outbox_only_check_accepts_registered_report(repo, nested):
    from clutch.journal import EventType

    name = f"nested/{SAMPLE_REPORT}" if nested else SAMPLE_REPORT
    commands = (f"mkdir -p tickets/{STEM}/nested\n" if nested else "") + f"cp source.json tickets/{STEM}/{name}"
    ctx, ticket = await report_context(repo, verification=commands)
    run = await run_stages(ctx, ticket)
    assert outcomes(run) == {"implement": "ok", "check": "ok", "review": "ok"}
    assert await ctx.git.diff_names(repo, "main", STEM) == []
    assert run.results["check"].artifact.changed_files == []
    assert run.results["review"].artifact.reviewed_sha == run.results["implement"].artifact.produced_at_sha
    completions = [e for e in ctx.driver.journal.read() if e.type == EventType.EFFECT_COMPLETION]
    rel = f"tickets/{STEM}/{name}"
    assert not any((e.key or "").startswith(f"ticket-plane/{STEM}/0/") for e in completions)
    assert SampleReport.model_validate_json((ctx.worktree(STEM) / rel).read_bytes()).model_dump_json() == _report_bytes()
    assert not (repo / rel).exists()


@pytest.mark.asyncio
@pytest.mark.parametrize("case", ["none", "records", "unknown", "foreign", "malformed", "implement", "inherited", "dirty-tracked", "dirty-untracked"])
async def test_outbox_only_check_requires_current_report(repo, case):
    commands = {
        "records": f"cp source.json tickets/{STEM}/review.md",
        "unknown": f"cp source.json tickets/{STEM}/unknown.json",
        "foreign": f"mkdir -p tickets/foreign\ncp source.json tickets/foreign/{SAMPLE_REPORT}",
        "malformed": f"cp source.json tickets/{STEM}/{SAMPLE_REPORT}",
        "dirty-tracked": f"cp source.json tickets/{STEM}/{SAMPLE_REPORT}",
        "dirty-untracked": f"cp source.json tickets/{STEM}/{SAMPLE_REPORT}",
    }

    def act(req):
        if case == "implement":
            (req.worktree / f"tickets/{STEM}/{SAMPLE_REPORT}").write_text(_report_bytes())
        if case.startswith("dirty"):
            path = "clutch/thing.py" if case == "dirty-tracked" else "clutch/untracked.py"
            (req.worktree / path).write_text("uncommitted\n")
        return implement_reply()

    ctx, ticket = await report_context(repo, verification=commands.get(case, "true"), script=[act], source='{"invalid":true}' if case == "malformed" else None)
    if case == "inherited":
        rel = f"tickets/{STEM}/{SAMPLE_REPORT}"
        ctx.fs.write(repo / rel, _report_bytes().encode())
        await ctx.git.add(repo, [rel])
        await ctx.git.commit(repo, "inherited report rejection fixture")
    run = await run_stages(ctx, ticket)
    assert outcomes(run) == {"implement": "ok", "check": "gate_failed"}
    assert not run.results["check"].artifact.passed
    assert run.last[1].findings and all(f.paved_road for f in run.last[1].findings)
    assert len(ctx.driver.llm.requests) == 1
    if case in {"implement", "inherited"}:
        assert not list((ctx.worktree(STEM) / f"tickets/{STEM}").rglob(SAMPLE_REPORT))


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["red", "missing", "invalid"])
async def test_outbox_only_check_failure_never_admits(repo, monkeypatch, failure):
    from clutch.journal import EventType

    commands = f"cp source.json tickets/{STEM}/{SAMPLE_REPORT}"
    if failure == "red":
        commands += "\nfalse"
    elif failure == "missing":
        commands = f"true --out=tickets/{STEM}/{SAMPLE_REPORT}"
    ctx, ticket = await report_context(repo, verification=commands, script=[agent({})], source='{"invalid":true}' if failure == "invalid" else None)
    run = await run_stages(ctx, ticket)
    assert outcomes(run) == {"implement": "ok", "check": "gate_failed"}
    assert not run.last[1].artifact.passed
    assert all(f.code == "verification" and f.paved_road for f in run.last[1].findings)
    events = ctx.driver.journal.read()
    assert not any(e.type == EventType.STATE_TRANSITION and e.body.get("to") == "merged" for e in events)
    assert not any((e.key or "").startswith("merge/") for e in events)

    if failure == "invalid":
        assert not any(e.body.get("signal") == "check_invoice" for e in events)


@pytest.mark.asyncio
@pytest.mark.parametrize("case", ["valid", "purge", "missing", "invalid", "machinery"])
async def test_review_baseline_report_registered_in_worktree(repo, tmp_path, case):
    from clutch import stages
    from clutch.artifacts import REVIEW_BASELINE_REPORT, ReviewBaselineReport
    from eval import harness
    from tests.integration.test_eval_harness import report_fixture

    data_dir = tmp_path / "grade"
    data_dir.mkdir()
    report, _, _ = report_fixture(data_dir)
    source = data_dir / "canonical.json"
    harness.write_report(source, report, fs=LocalFileSystem())
    assert ReviewBaselineReport.model_validate_json(source.read_bytes()) == report
    assert stages.KNOWN_ARTIFACTS[REVIEW_BASELINE_REPORT] is ReviewBaselineReport
    target = f"tickets/{STEM}/{REVIEW_BASELINE_REPORT}"
    verification = f"cp source.json {target}" if case in {"valid", "purge", "invalid"} else f"true --out={target}" if case == "missing" else "true"
    captured = []

    def act(req):
        if case in {"purge", "machinery"}:
            path = req.worktree / target
            path.write_text('{"stale":true}')
            captured.append(path)
        return implement_reply()

    ctx, ticket = await report_context(repo, verification=verification, source='{"invalid":true}' if case == "invalid" else source.read_text(), script=[act, verdict()])
    if case == "purge":
        execute = ctx.exec_.run

        async def observe(argv, **kwargs):
            if argv[0] == "cp":
                assert not (ctx.worktree(STEM) / target).exists()
            return await execute(argv, **kwargs)

        ctx.exec_.run = observe
    result = await run_stages(ctx, ticket)
    expected = "gate_failed" if case in {"missing", "invalid", "machinery"} else "ok"
    assert result.results["check"].outcome == expected
    assert not (repo / target).exists()
    if expected == "ok":
        assert ReviewBaselineReport.model_validate_json((ctx.worktree(STEM) / target).read_bytes()) == report
    elif captured:
        assert not captured[0].exists()


def test_scope_fence_refuses_a_plan_edit(repo):
    from dataclasses import replace

    from clutch import stages
    from tests.config_helpers import context

    author(repo)
    ctx = context(repo, [])
    ticket = validate_ticket(STEM, (repo / "tickets" / STEM / "ticket.md").read_text(), repo)
    ticket = replace(ticket, scope_fence=("CLUTCH_PLAN.md#19.P3.row",))

    async def scenario():
        ctx.fs.write(repo / "CLUTCH_PLAN.md", b"## 19. Plan\n\n### 19.P3.row Row\n\nold\n")
        await ctx.git.add(repo, ["CLUTCH_PLAN.md"])
        await ctx.git.commit(repo, "plan base")
        await ctx.git.worktree_add(repo, ctx.worktree(STEM), STEM, "main")
        ctx.fs.write(ctx.worktree(STEM) / "CLUTCH_PLAN.md", b"## 19. Plan\n\n### 19.P3.row Row\n\nnew\n")
        await ctx.git.add(ctx.worktree(STEM), ["CLUTCH_PLAN.md"])
        await ctx.git.commit(ctx.worktree(STEM), "edit plan")
        result = ScopeFenceGate().check(await stages.gather_safety_evidence(ctx, ticket, "ok"), ctx.worktree(STEM))
        assert result.verdict == "fail"
        assert result.findings[0].path == "CLUTCH_PLAN.md"

    asyncio.run(scenario())


def test_verification_records_each_command_seconds(repo, monkeypatch):
    from datetime import timedelta

    from tests.drain_helpers import Clock

    clock = Clock()
    original = SubprocessExec.run

    async def timed(self, argv, **kwargs):
        if argv[0] in {"grep", "env"}:
            clock.now += timedelta(seconds=13 if argv[0] == "grep" else 29)
        return await original(self, argv, **kwargs)

    monkeypatch.setattr(SubprocessExec, "run", timed)
    original_driver = Driver.from_config.__func__

    def configured(cls, *args, **kwargs):
        kwargs["clock"] = clock
        return original_driver(cls, *args, **kwargs)

    monkeypatch.setattr(Driver, "from_config", classmethod(configured))
    run(repo, [agent({"clutch/thing.py": "ok\n"}), verdict()])
    invoice = Invoice.model_validate_json((load_config(None, cwd=repo).worktree_root / STEM / "tickets" / STEM / "checks.json").read_text())
    assert [result.seconds for result in invoice.verification] == [13.0, 29.0]


def test_incomplete_stops_after_implement_with_its_run_record(repo):
    result, llm, _ = run(repo, [lambda req: implement_reply("incomplete")])

    assert outcomes(result) == {"implement": "incomplete"}  # Mapping it to another outcome loses the terminal.
    assert result.last[1].findings == []  # A stopping reply must not invent a defect.
    assert "## Outcome\n\nincomplete\n" in (load_config(None, cwd=repo).worktree_root / STEM / "tickets" / STEM / "run.md").read_text()  # The record must retain the outcome.
    assert len(llm.requests) == 1  # Continuing to Check or Review makes another call.
