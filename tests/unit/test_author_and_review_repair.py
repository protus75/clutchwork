"""Tests for automatic authoring repair retries, escalation, rework split, and snag recovery."""

import json
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest

from clutch import pipeline as p
from clutch import unified_serve as unified
from clutch.llm import TIERS, FakeLLM
from clutch.statedb import StateDB
from clutch.unified_serve import UnifiedServe, build_unified_serve
from tests.git_fake import GitFake

pytestmark = pytest.mark.asyncio

VALID_DRAFT = """---
state: confirmed
source: human
priority: P1
kind: feature
---
## Depends on
none
## Context
- app.py
## Goal / Why
Return the project name cleanly.
## Scope in / Scope out
Change `app.py` only.
## Scope fence
- app.py
## Boundary contract
none
- reason: Local edit
## Acceptance criteria
1. `app.py` returns the project name.
## Verification
```
python app.py
```
## Definition of rejected
Missing project name.
## Time budget
- expected: 10m
- stuck: 20m
"""

LINT_BAD_DRAFT = VALID_DRAFT.replace("Change `app.py` only.", "Change `app.py` and mention `docs/roadmap.md`.")


def _make_project(db: StateDB, tmp_path: Path) -> dict:
    repo = tmp_path / "repo"
    repo.mkdir(exist_ok=True)
    (repo / "app.py").write_text("print('ok')\n")
    (repo / "docs").mkdir(exist_ok=True)
    (repo / "docs" / "roadmap.md").write_text("# Roadmap\n")
    return db.register_project(slug="demo", root_path=str(repo), default_branch="main", check_profile={})


async def test_author_and_review_repairs_lint_snag_automatically(tmp_path):
    with StateDB(tmp_path / "state.duckdb") as db:
        project = _make_project(db, tmp_path)
        calls = []

        async def author_fn(*, stem, retry_findings="none", previous_reply="none", escalated=False, **kwargs):
            calls.append((retry_findings, previous_reply, escalated))
            if len(calls) == 1:
                return LINT_BAD_DRAFT.format(stem=stem)
            return VALID_DRAFT.format(stem=stem)

        async def review_fn(*, stem, ticket_text, **kwargs):
            return p.RequisitionResult(verdict="approve", summary="looks good")

        ticket = await p.author_and_review(
            db=db,
            git=GitFake(rev_parse="base-sha"),
            project_id=project["id"],
            stem="fix-one",
            author_fn=author_fn,
            review_fn=review_fn,
            state="confirmed",
        )
        rev = db.get_ticket_revision(ticket_id=ticket["ticket_id"])
        assert len(calls) == 2
        assert calls[0] == ("none", "none", False)
        assert "docs/roadmap.md" in calls[1][0]
        assert calls[1][1] == LINT_BAD_DRAFT.format(stem="fix-one")
        assert calls[1][2] is False
        assert rev["review_status"] == "approve"
        assert rev["spec"]["lint_findings"] == []


async def test_author_and_review_repairs_requisition_snag_automatically(tmp_path):
    with StateDB(tmp_path / "state.duckdb") as db:
        project = _make_project(db, tmp_path)
        author_calls = []
        review_calls = 0

        async def author_fn(*, stem, retry_findings="none", previous_reply="none", escalated=False, **kwargs):
            author_calls.append((retry_findings, escalated))
            return VALID_DRAFT.format(stem=stem)

        async def review_fn(*, stem, ticket_text, **kwargs):
            nonlocal review_calls
            review_calls += 1
            if review_calls == 1:
                return p.RequisitionResult(
                    verdict="snag",
                    summary="missing detail",
                    findings=[{"code": "scope", "message": "clarify return type", "paved_road": "name the return type"}],
                )
            return p.RequisitionResult(verdict="approve", summary="approved")

        ticket = await p.author_and_review(
            db=db,
            git=GitFake(rev_parse="base-sha"),
            project_id=project["id"],
            stem="fix-req",
            author_fn=author_fn,
            review_fn=review_fn,
            state="confirmed",
        )
        rev = db.get_ticket_revision(ticket_id=ticket["ticket_id"])
        assert len(author_calls) == 2
        assert "clarify return type" in author_calls[1][0]
        assert rev["review_status"] == "approve"


async def test_author_and_review_escalates_model_after_retries_exhausted(tmp_path):
    with StateDB(tmp_path / "state.duckdb") as db:
        project = _make_project(db, tmp_path)
        seen = []

        async def author_fn(*, stem, retry_findings="none", previous_reply="none", escalated=False, **kwargs):
            seen.append(escalated)
            return VALID_DRAFT.format(stem=stem) if escalated else LINT_BAD_DRAFT.format(stem=stem)

        async def review_fn(*, stem, ticket_text, **kwargs):
            return p.RequisitionResult(verdict="approve", summary="ok")

        ticket = await p.author_and_review(
            db=db,
            git=GitFake(rev_parse="base-sha"),
            project_id=project["id"],
            stem="fix-esc",
            author_fn=author_fn,
            review_fn=review_fn,
            state="confirmed",
            max_repairs=2,
        )
        rev = db.get_ticket_revision(ticket_id=ticket["ticket_id"])
        assert seen == [False, False, False, True]
        assert rev["review_status"] == "approve"


async def test_author_and_review_splits_via_rework_after_escalation_fails(tmp_path):
    with StateDB(tmp_path / "state.duckdb") as db:
        project = _make_project(db, tmp_path)

        async def author_fn(*, stem, retry_findings="none", previous_reply="none", escalated=False, **kwargs):
            return LINT_BAD_DRAFT.format(stem=stem)

        async def review_fn(*, stem, ticket_text, **kwargs):
            return p.RequisitionResult(verdict="approve", summary="ok")

        async def rework_fn(*, stem, ticket_text, findings, **kwargs):
            return p.AuthorReworkResult(
                action="split",
                proposals=[
                    ("part-one", VALID_DRAFT.format(stem="part-one")),
                    ("part-two", VALID_DRAFT.format(stem="part-two")),
                ],
                summary="split",
            )

        ticket = await p.author_and_review(
            db=db,
            git=GitFake(rev_parse="base-sha"),
            project_id=project["id"],
            stem="oversized",
            author_fn=author_fn,
            review_fn=review_fn,
            rework_fn=rework_fn,
            state="confirmed",
            max_repairs=1,
        )
        stems = sorted(t["stem"] for t in db.list_tickets())
        assert stems == ["part-one", "part-two"]
        assert ticket["stem"] == "part-one"
        for t in db.list_tickets():
            assert db.get_ticket_revision(ticket_id=t["ticket_id"])["review_status"] == "approve"


async def test_unified_serve_recovers_existing_snag_ticket(tmp_path):
    with StateDB(tmp_path / "state.duckdb") as db:
        project = _make_project(db, tmp_path)
        row = db.add_impromptu_row(project="demo", stem="parked-snag", kind="bug", priority="P0", content="Fix app.py")
        # Seed a previously parked snag ticket (as left by an older daemon).
        bad_ticket = db.upsert_ticket(
            project_id=project["id"],
            stem="parked-snag",
            source_kind="impromptu",
            source_row_id=row["row_id"],
            base_sha="base-sha",
            kind="bug",
            priority="P0",
            state="snag",
            spec={
                "markdown": LINT_BAD_DRAFT.format(stem="parked-snag"),
                "goal": "Return the project name cleanly.",
                "depends": [],
                "runs_before": [],
                "context": ["app.py"],
                "on_demand": [],
                "verification": [["python", "app.py"]],
                "lint_findings": [{"code": "ticket_schema", "message": "unfenced docs/roadmap.md", "paved_road": "drop the mention"}],
                "requisition": None,
            },
            fence=["app.py"],
            boundary={"markdown": "none"},
            review_status="snag",
        )
        received = []

        async def author_fn(*, stem, retry_findings="none", previous_reply="none", escalated=False, **kwargs):
            received.append((stem, retry_findings, previous_reply))
            return VALID_DRAFT.format(stem=stem)

        async def review_fn(*, stem, ticket_text, **kwargs):
            return p.RequisitionResult(verdict="approve", summary="approved")

        serve = UnifiedServe(
            db=db,
            git=GitFake(rev_parse="base-sha"),
            exec_=Mock(),
            worktrees_root=tmp_path / "trees",
            author_fn=author_fn,
            req_review_fn=review_fn,
            implement_fn=AsyncMock(),
            code_review_fn=AsyncMock(),
        )
        authored = await serve.author_frontier()
        assert authored == [bad_ticket["ticket_id"]]
        assert len(received) == 1
        assert "unfenced docs/roadmap.md" in received[0][1]
        refreshed = db.get_ticket(ticket_id=bad_ticket["ticket_id"])
        rev = db.get_ticket_revision(ticket_id=bad_ticket["ticket_id"])
        assert refreshed["state"] == "confirmed"
        assert rev["review_status"] == "approve"


async def test_build_unified_serve_escalates_author_tier_validly(tmp_path):
    with StateDB(tmp_path / "state.duckdb") as db:
        project = _make_project(db, tmp_path)
        row = db.add_impromptu_row(project="demo", stem="esc-tier", kind="bug", priority="P0", content="Fix app.py")
        llm = FakeLLM([json.dumps(dict(stem="esc-tier", ticket=VALID_DRAFT)), json.dumps(dict(stem="esc-tier", ticket=VALID_DRAFT))])
        loop = build_unified_serve(db, state_dir=tmp_path, llm_factory=lambda **kwargs: llm)
        await loop.author_fn(project=project, stem="esc-tier", source_kind="impromptu", source_row_id=row["row_id"], sibling_stems=[], escalated=False)
        await loop.author_fn(project=project, stem="esc-tier", source_kind="impromptu", source_row_id=row["row_id"], sibling_stems=[], escalated=True)
        normal_tier, escalated_tier = [req.tier for req in llm.requests]
        assert normal_tier in TIERS and escalated_tier in TIERS
        assert TIERS.index(escalated_tier) == min(TIERS.index(normal_tier) + 1, len(TIERS) - 1)


async def test_run_check_captures_failed_command_output(tmp_path):
    with StateDB(tmp_path / "state.duckdb") as db:
        repo = tmp_path / "repo"
        repo.mkdir()
        (repo / "app.py").write_text("print('ok')\n")
        project = db.register_project(slug="demo", root_path=str(repo), default_branch="main", check_profile={"test_argv": ["pytest"]})
        ticket = db.upsert_ticket(
            project_id=project["id"],
            stem="check-out",
            source_kind="impromptu",
            base_sha="base",
            kind="bug",
            priority="P0",
            state="confirmed",
            spec={"markdown": VALID_DRAFT, "goal": "g", "depends": [], "runs_before": [], "context": ["app.py"], "on_demand": [], "verification": [], "lint_findings": [], "requisition": None},
            fence=["app.py"],
            boundary={"markdown": "none"},
            review_status="approve",
        )
        db.record_handoff(
            ticket_id=ticket["ticket_id"],
            attempt_no=1,
            rev=1,
            worktree_path=str(repo),
            branch_sha="head",
            stage="run_record",
            status="completed",
            rung="default",
            payload={"outcome": "ok", "summary": "done"},
        )
        git = GitFake(rev_parse="head", diff_names=["app.py"])
        exec_ = Mock(run=AsyncMock(return_value=(1, "FAILED tests/unit/test_foo.py::test_bar", "AssertionError: boom")))
        checks = await p.run_check(db=db, git=git, exec_=exec_, ticket_id=ticket["ticket_id"], attempt_no=1, worktree=repo)
        assert checks["passed"] is False
        assert checks["commands"] == [{"argv": ["pytest"], "rc": 1, "stdout": "FAILED tests/unit/test_foo.py::test_bar", "stderr": "AssertionError: boom"}]


async def test_requisition_render_over_bound_returns_snag_instead_of_crashing(tmp_path):
    with StateDB(tmp_path / "state.duckdb") as db:
        repo = tmp_path / "repo"
        repo.mkdir()
        (repo / "app.py").write_text("x" * 450_000)
        project = db.register_project(slug="demo", root_path=str(repo), default_branch="main", check_profile={})
        loop = build_unified_serve(db, state_dir=tmp_path, llm_factory=lambda **kwargs: FakeLLM([]))
        result = await loop.req_review_fn(project=project, stem="big-ctx", ticket_text=VALID_DRAFT)
        assert result.verdict == "snag"
        assert result.findings[0]["code"] == "render_bound"
        assert "400000" in result.summary
