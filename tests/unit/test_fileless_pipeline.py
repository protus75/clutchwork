# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Unit tests for the fileless pipeline stages (author/review, implement, fence checks, diagnose/rework retry, already-satisfied settle, merge refusals and squash merge) using mocked git and process exec.
# relates: [clutch/git.py, clutch/pipeline.py, clutch/seams.py, clutch/statedb.py, tests/unit/test_fileless_handoff_store.py]
# owner: engine
# verified: 82b501a7
# hash: 91b7799698fc4d792acc61ca89592132806cb11007867fcff3de35ecc89a902b
from unittest.mock import Mock, call

import pytest

from clutch import pipeline as p
from clutch.git import GitError, RebaseRefused
from clutch.seams import ProcessExec
from clutch.statedb import RevisionConflictError, StateDB
from tests.git_fake import GitFake
from tests.unit.test_fileless_handoff_store import TEXT

pytestmark = pytest.mark.asyncio
DRAFT = (
    TEXT.replace("priority: P1", "priority: P0")
    .replace("kind: feature", "kind: chore")
    .replace("## Goal", "## On-demand\n- extra.py\n## Boundary contract\nnone\n- reason: Local edit\n## Goal")
    .replace("## Acceptance", "- extra.py\n## Acceptance")
)
INVALID = DRAFT.replace("20m", "25m")
ENV = {"PATH": "bin", "VIRTUAL_ENV": "engine", "PYTHONPATH": "engine", "MODE": "old"}
PROFILE = {"test_argv": ["test"], "gate_argv": [["gate"], ["lint"]], "env": {"MODE": "new"}}


class Rig:
    def __init__(self, db, root):
        self.db = db
        self.repo = root / "repo"
        self.repo.mkdir()
        (self.repo / "app.py").write_text("checkout")
        (self.repo / "extra.py").touch()
        self.root = root / "trees"
        self.tree = self.root / "demo" / "middle"
        self.pid = db.register_project(slug="demo", root_path=self.repo, check_profile=PROFILE)["id"]
        db.add_impromptu_row(project="demo", stem="middle", content="fix")
        for stem in ("earlier", "later"):
            db.upsert_ticket(project_id=self.pid, stem=stem, source_kind="manual", base_sha="old", spec={"depends": [], "runs_before": []}, kind="feature", priority="P1", fence=[], boundary={})
        self.files = ["app.py"]
        self.exec = Mock(spec=ProcessExec)
        self.exec.run.return_value = (0, "", "")
        self.evidence = Mock()
        self.evidence.put_blob.side_effect = lambda data: "ref-" + data.decode()
        self.text = DRAFT
        self.revised = DRAFT.replace("Return", "Show")
        self.verdict = "approve"
        self.worker = p.WorkerHandoffPayload(outcome="ok", summary="done", rejected_simpler_approach="no edit fails", raw_output=b"worker")
        self.reviews = ["approve"]
        self.action = "rework"
        self.calls = []
        self.args = dict(db=db, project_id=self.pid, stem="middle", source_row_id=1, author_fn=self.author, evidence=self.evidence)

        self.set_git()

    def set_git(self, **overrides):
        defaults = dict(
            rev_parse=lambda repo, ref: "base" if ref == "main" else "head",
            diff_names=lambda repo, base, stem: self.files,
            diff="+project",
            merge_squash="squashed",
            worktree_add=self.add,
        )
        self.git = GitFake(**(defaults | overrides))
        self.args["git"] = self.git

    def add(self, repo, path, branch, start):
        path.mkdir(parents=True, exist_ok=True)
        (path / "app.py").write_text("pinned")

    async def author(self, *, project, stem, base_sha, source_kind, source_row_id, sibling_stems):
        self.calls.append(("author", sibling_stems))
        return self.text

    async def req(self, *, project, stem, base_sha, ticket_text):
        self.calls.append("req")
        return p.RequisitionResult(verdict=self.verdict, reason_code="out-of-scope" if self.verdict == "rma" else None, summary="draft", provider="local", model="small", raw_output=b"req")

    async def implement(self, *, ticket, revision, attempt_no, worktree, branch, context, lessons):
        self.calls.append(("worker", attempt_no, revision["rev"], branch, context, lessons))
        return self.worker

    async def review(self, *, ticket, revision, run_record, checks, diff, branch_sha):
        self.calls.append(("review", run_record["summary"], checks["passed"], diff, branch_sha))
        return p.ReviewResult(verdict=self.reviews.pop(0), summary="reviewed", raw_output=b"review")

    async def diagnose(self, *, ticket, revision, handoffs, worktree, branch_sha):
        self.calls.append(("diagnose", {r["stage"] for r in handoffs}))
        return p.DiagnosisResult(root_cause="missing case", action=self.action, summary="diagnosed", lessons=["cover case"], raw_output=b"cause")

    async def rework(self, *, ticket, revision, handoffs, diagnosis, worktree, branch_sha):
        self.calls.append(("rework", diagnosis["root_cause"]))
        return p.ReworkResult(ticket_text=self.revised, summary="edited", raw_output=b"edit")

    async def run(self, **overrides):
        args = dict(
            **self.args,
            exec_=self.exec,
            env=ENV,
            worktrees_root=self.root,
            req_review_fn=self.req,
            implement_fn=self.implement,
            code_review_fn=self.review,
            diagnose_fn=self.diagnose,
            rework_fn=self.rework,
        )
        return await p.run_fileless_ticket(**(args | overrides))

    async def prepare(self):
        ticket = await p.author_and_review(**self.args, review_fn=self.req)
        return dict(db=self.db, git=self.git, ticket_id=ticket["ticket_id"], attempt_no=1)

    def handoff(self, args, stage, payload):
        self.db.record_handoff(ticket_id=args["ticket_id"], attempt_no=1, rev=1, worktree_path=self.tree, branch_sha="head", stage=stage, status="completed", rung="default", payload=payload)


@pytest.fixture
def rig(tmp_path):
    with StateDB(tmp_path / "db") as db:
        yield Rig(db, tmp_path)


async def test_helpers():
    # Reject extra subject lines, invented row numbers and missing namespace.
    assert p.squash_commit_message("app", "change", "\n Title\nmore", "abc", source_kind="roadmap") == "clutch(app:change): Title\n\nClutch-Ticket: app:change\nClutch-Reviewed-Sha: abc\n"
    assert p.branch_name("fix") == "clutch/fix"
    # A permissive tickets prefix must still fail while its sibling passes.
    assert [f["path"] for f in p.check_fence_files(["lib/a", "lib2/b", "tickets/x"], ["lib", "tickets"])] == ["lib2/b", "tickets/x"]
    assert p.target_env(ENV, PROFILE) == {"PATH": "bin", "MODE": "new"}


async def test_author_and_review(rig):
    args = await rig.prepare()
    rev = rig.db.get_ticket_revision(ticket_id=args["ticket_id"])
    # Catch dropped sections, swapped edges and raw bytes instead of a blob reference.
    assert rig.calls == [("author", ["earlier", "later"]), "req"]
    assert (rev["base_sha"], rev["review_status"], rev["fence"], rev["boundary"]) == ("base", "approve", ["app.py", "extra.py"], {"markdown": "none\n- reason: Local edit"})
    assert rev["spec"] == dict(
        markdown=DRAFT,
        goal="Return the project name.",
        depends=["earlier"],
        runs_before=["later"],
        context=["app.py"],
        on_demand=["extra.py"],
        verification=[["python", "app.py"]],
        lint_findings=[],
        requisition=dict(verdict="approve", reason_code=None, summary="draft", findings=[], provider="local", model="small", evidence_ref="ref-req"),
    )


async def test_author_and_review_parseable_lint_failure_stores_snag(rig):
    rig.text = INVALID
    args = await rig.prepare()
    ticket = rig.db.get_ticket(ticket_id=args["ticket_id"])
    rev = rig.db.get_ticket_revision(ticket_id=args["ticket_id"])
    # Reject default metadata or review of a lint snag after exhausting repair retries.
    assert (ticket["priority"], ticket["kind"], rev["review_status"], rev["spec"]["requisition"], rig.calls) == ("P0", "chore", "snag", None, [("author", ["earlier", "later"])] * 4)
    assert "not twice" in rev["spec"]["lint_findings"][0]["message"]


async def test_author_and_review_malformed_draft_raises_and_writes_nothing(rig):
    rig.text = "bad"
    with pytest.raises(p.PipelineError) as caught:
        await rig.run()
    # No placeholder revision, lost findings or premature review after exhausting repair retries.
    assert caught.value.findings and rig.calls == [("author", ["earlier", "later"])] * 4
    assert [t["stem"] for t in rig.db.list_tickets()] == ["earlier", "later"]


async def test_run_implement_none_without_handoff_raises(rig):
    rig.worker = None
    with pytest.raises(p.PipelineError, match="run_record"):
        await rig.run()


async def test_run_implement_cleans_leftover_worktree_and_branch(rig):
    args = await rig.prepare()
    rig.tree.mkdir(parents=True)
    rig.worker = None
    rig.handoff(args, "run_record", {"summary": "from MCP", "outcome": "ok"})
    result = await p.run_implement(**args, worktrees_root=rig.root, implement_fn=rig.implement)
    # Wrong order leaves an occupied branch, a synthesized record loses MCP data.
    assert rig.git.calls[1:5] == [
        ("worktree_remove", (rig.repo, rig.tree), {}),
        ("rev_parse", (rig.repo, "refs/heads/clutch/middle"), {}),
        ("branch_delete", (rig.repo, "clutch/middle"), {}),
        ("worktree_add", (rig.repo, rig.tree, "clutch/middle", "base"), {}),
    ]
    assert result["summary"] == "from MCP"


@pytest.mark.parametrize("path", ["other.py", "tickets/x"])
async def test_check_fence(rig, path):
    rig.files = [path]
    result = await rig.run(diagnose_fn=None)
    # An ignored fence would approve and merge.
    assert result.state == "escalated"
    (checks,) = rig.db.list_stage_handoffs(ticket_id=result.ticket_id, stage="checks")
    assert checks["payload"]["fence_findings"][0]["path"] == path


async def test_run_check_already_satisfied_with_diff_fails(rig):
    rig.worker = rig.worker.model_copy(update={"outcome": "already_satisfied"})
    result = await rig.run(max_attempts=1)
    # The path passes the fence. Only the false no-op claim should fail.
    (checks,) = rig.db.list_stage_handoffs(ticket_id=result.ticket_id, stage="checks")
    assert (result.state, checks["payload"]["passed"], checks["payload"]["fence_findings"][0]["code"]) == ("escalated", False, "already_satisfied")


async def test_happy_path(rig):
    rig.set_git(
        worktree_remove=Mock(side_effect=[GitError([], 128, "", "missing worktree"), None]), rev_parse=Mock(side_effect=["base", GitError([], 128, "", "missing branch"), "head", "head", "head"])
    )
    result = await rig.run()
    # Check every gate in order with the target environment, then merge only the reviewed work.
    assert rig.exec.run.call_args_list == [call([name], cwd=rig.tree, env={"PATH": "bin", "MODE": "new"}, timeout=None) for name in ("test", "gate", "lint")]
    assert rig.calls[-1] == ("review", "done", True, "+project", "head")
    assert (result.state, result.merged_sha, rig.db.get_ticket(ticket_id=result.ticket_id)["state"]) == ("merged", "squashed", "merged")
    assert rig.git.calls[-4:] == [
        ("rebase", (rig.tree, "main"), {}),
        ("merge_squash", (rig.repo, "clutch/middle", "clutch(demo:middle): Return the project name.\n\nClutch-Ticket: demo:middle\nClutch-Row: impromptu#1\nClutch-Reviewed-Sha: head\n"), {}),
        ("worktree_remove", (rig.repo, rig.tree), {}),
        ("branch_delete", (rig.repo, "clutch/middle"), {}),
    ]


async def test_rework_and_retry(rig):
    rig.exec.run.side_effect = [(rc, "", "") for rc in (0, 1, 0, 0, 0, 0)]
    result = await rig.run()
    # A skipped gate, checkout Context, stale revision or lost lesson changes this trace.
    assert rig.calls[2:] == [
        ("worker", 1, 1, "clutch/middle", ["pinned"], []),
        ("diagnose", {"run_record", "checks"}),
        ("rework", "missing case"),
        ("worker", 2, 2, "clutch/middle", ["pinned"], ["cover case"]),
        ("review", "done", True, "+project", "head"),
    ]
    assert (result.state, result.attempts, rig.db.get_ticket_revision(ticket_id=result.ticket_id)["spec"]["markdown"]) == ("merged", 2, rig.revised)
    assert {r["payload"]["evidence_ref"] for r in rig.db.list_stage_handoffs(ticket_id=result.ticket_id) if r["stage"] != "checks"} == {"ref-worker", "ref-cause", "ref-edit", "ref-review"}


@pytest.mark.parametrize("text", ["bad", INVALID])
async def test_run_rework_invalid_text_keeps_rev_and_stops_before_implement(rig, text):
    rig.revised = text
    rig.reviews = ["snag", "approve"]
    result = await rig.run()
    # Never advance or dispatch again after either syntax or lint failure.
    assert (result.state, rig.db.get_ticket(ticket_id=result.ticket_id)["current_rev"], sum(c[0] == "worker" for c in rig.calls)) == ("snag", 1, 1)
    (attempt,) = rig.db.list_attempts(ticket_id=result.ticket_id)
    (row,) = rig.db.list_stage_handoffs(ticket_id=result.ticket_id, stage="rework")
    payload = row["payload"]
    assert (attempt["status"], payload["valid"], payload["rev"], bool(payload["lint_findings"])) == ("snag", False, 1, True)


async def test_run_rework_stale_expected_rev_raises_revision_conflict(rig):
    async def race(*, ticket, revision, handoffs, diagnosis, worktree, branch_sha):
        await rig.prepare()
        return p.ReworkResult(ticket_text=DRAFT, summary="late")

    rig.reviews = ["rma"]
    # A blind upsert would overwrite the concurrent edit.
    with pytest.raises(RevisionConflictError):
        await rig.run(rework_fn=race)


@pytest.mark.parametrize("verdict,sha,files,message", [("snag", "head", ["app.py"], "approve"), ("approve", "old", ["app.py"], "approve"), ("approve", "head", ["tickets/x"], "Forbidden")])
async def test_merge_refusals(rig, verdict, sha, files, message):
    args = await rig.prepare()
    rig.handoff(args, "review", dict(verdict=verdict, reviewed_sha=sha))
    rig.files = files
    # Each case violates only one approval or path requirement.
    with pytest.raises(p.PipelineError, match=message):
        await p.merge_squash(**args, worktree=rig.tree)
    assert "rebase" not in [method for method, _, _ in rig.git.calls]


async def test_merge_squash_rebase_refused_raises_pipeline_error(rig):
    rig.set_git(rebase=RebaseRefused([], 1, "", "conflict"))
    with pytest.raises(p.PipelineError, match="Rebase"):
        await rig.run()
    # A refused rebase must leave both Git and DB unmerged.
    assert "merge_squash" not in [method for method, _, _ in rig.git.calls]
    assert rig.db.get_ticket(project_id=rig.pid, stem="middle")["state"] == "confirmed"


async def test_run_fileless_ticket_already_satisfied_settles_without_review_or_merge(rig):
    rig.worker = rig.worker.model_copy(update={"outcome": "already_satisfied"})
    rig.files = []
    rig.reviews = []
    result = await rig.run()
    # No review (empty review queue), merge, fabricated SHA or leaked branch.
    assert (result.state, result.merged_sha, rig.db.get_ticket(ticket_id=result.ticket_id)["state"], rig.db.list_impromptu_rows()[0]["state"]) == (
        "already_satisfied",
        None,
        "already_satisfied",
        "already_satisfied",
    )
    assert "merge_squash" not in [method for method, _, _ in rig.git.calls]
    assert "rebase" not in [method for method, _, _ in rig.git.calls]
    assert rig.git.calls[-2:] == [("worktree_remove", (rig.repo, rig.tree), {}), ("branch_delete", (rig.repo, "clutch/middle"), {})]


@pytest.mark.parametrize("passed,files", [(False, []), (True, ["app.py"])])
async def test_noop_requires_proof(rig, passed, files):
    args = await rig.prepare()
    rig.handoff(args, "checks", dict(passed=passed, changed_files=files))
    with pytest.raises(p.PipelineError, match="empty diff"):
        await p.settle_already_satisfied(**args, worktree=rig.tree)


@pytest.mark.parametrize("state", ["premise_failed", "incomplete", "snag", "rma"])
async def test_early_stop(rig, state):
    worker = state in ("premise_failed", "incomplete")
    if worker:
        rig.worker = rig.worker.model_copy(update={"outcome": state})
    else:
        rig.verdict = state
    result = await rig.run()
    # Requisition stops before dispatch, worker refusal before checks.
    assert (result.state, result.attempts) == (state, int(worker))
    rig.exec.run.assert_not_awaited()


@pytest.mark.parametrize("action,expected", [("retry", "merged"), ("escalate", "escalated"), ("rework", "escalated")])
async def test_diagnosis_actions(rig, action, expected):
    rig.action = action
    rig.reviews = ["snag", "approve"]
    result = await rig.run(rework_fn=None)
    # A retry needs no new revision, rework requires a callback.
    assert result.state == expected


async def test_wrong_callback_type(rig):
    rig.worker = {"outcome": "ok"}
    with pytest.raises(p.PipelineError, match="WorkerHandoffPayload"):
        await rig.run()
