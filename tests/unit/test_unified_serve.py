# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Unit tests for unified serve: path and reference helpers, candidate ordering and dispatch selection, the author-ahead window, terminal outcomes, refresh before implement, preemption, and backfill, all using fake git and workers.
# relates: [clutch/pipeline.py, clutch/seams.py, clutch/statedb.py, clutch/unified_serve.py, tests/git_fake.py, tests/unit/test_fileless_handoff_store.py]
# owner: engine
# verified: 82b501a7
# hash: a60d5261c80769b28b9439ba83c09e0d458bfc31bc7d3b45d222d36ca0bfc1d5
import asyncio
from unittest.mock import AsyncMock, Mock

import duckdb
import pytest

from clutch import pipeline as p
from clutch import unified_serve as s
from clutch.seams import ProcessExec
from clutch.statedb import StateDB
from tests.git_fake import GitFake
from tests.unit.test_fileless_handoff_store import TEXT

DRAFT = TEXT.replace("- earlier\n## Runs before\n- later", "none").replace("state: confirmed", "state: draft")


def test_paths_and_refs():
    # Reject treating cross-project references as local, selectors as filenames, or sibling prefixes as subtrees.
    assert [s.normalize_ref("p", r) for r in ["one", "q:two"]] == [("p", "one"), ("q", "two")]
    assert s.extract_target_paths("edit `a.py::fn`, src/lib and file.md#part. a.py ../outside/y /outside/x https://example.org/x") == ["a.py", "src/lib", "file.md"]
    assert s.context_paths(["a#1", "b::fn", "a#2"]) == ["a", "b"]
    assert s.paths_overlap(["src"], ["src/lib/file"])
    assert not s.paths_overlap(["src/lib/file", "src2"], ["src"], ["src/lib"])
    revision = dict(fence=["src"], spec=dict(context=["notes.md#2"]))
    assert [s.revision_touched_by_diff(revision, [f]) for f in ["src/x", "notes.md", "src2"]] == [True, True, False]
    rows = [dict(row_id=i, milestone=str(i), state=state) for i, state in [(4, "confirmed"), (1, "already_satisfied"), (2, "merged"), (3, "confirmed")]]
    assert s.current_milestone(rows) == "3"
    assert s.current_milestone(rows[1:3]) is None


def test_tier_soft_edges_and_chains():
    # A diamond crossing projects and cycling back counts each descendant once.
    graph = {("p", "long"): dict(runs_before=["q:side"]), ("q", "side"): {}, ("p", "child"): dict(depends_on=["long"]), ("p", "end"): dict(depends_on=["child", "q:side"], runs_before=["long"])}
    assert s.row_chain_length(("p", "long"), graph) == 3

    def item(i, name, priority="P1", before=(), queue="impromptu"):
        return s.QueueItem(queue=queue, row_id=i, project_id="id", project_slug="p", stem=name, priority=priority, runs_before=before)

    items = [
        item(1, "short", queue="roadmap"),
        item(2, "long", queue="roadmap"),
        item(3, "urgent", "P3", queue="roadmap"),
        item(4, "first", "P0"),
        item(5, "before", "P3", ("first",)),
        item(6, "medium", "P2"),
        item(7, "normal"),
    ]
    assert [x.stem for x in s.order_candidates(items, graph, tier0_keys={("p", "urgent")})] == ["urgent", "normal", "medium", "before", "first", "long", "short"]
    cycle = [item(9, "late", before=("early",)), item(8, "early", before=("late",))]
    assert s.order_candidates(cycle, {}) == cycle[::-1]
    priorities = [item(10 - i, str(i), f"P{i}") for i in range(4)]
    assert s.order_candidates(priorities[::-1], {}) == priorities


def test_dispatch_waiter():
    def candidate(name, tier, *paths):
        return s.DispatchCandidate(ticket_id=name, stem=name, queue="roadmap" if tier == 2 else "impromptu", tier=tier, row_id=1, project_id="id", project_slug="p", priority="P1", fence=paths)

    active = candidate("active", 1, "a")
    waiter = candidate("waiting", 1, "a/x", "b")
    blocked = candidate("blocked", 2, "b/y")
    spare = candidate("spare", 2, "c")
    urgent = candidate("urgent", 0, "d")
    # Without a barrier blocked takes spare's slot. Shared paths release the waiter.
    assert s.select_dispatch([waiter, blocked, spare, urgent], [active], 2) == [urgent, spare]
    assert s.select_dispatch([waiter, blocked, spare], [active], 1, {"id": ["a/x"]}) == [waiter]


@pytest.fixture
def serve(tmp_path):
    with StateDB(tmp_path / "db", connect=lambda _: duckdb.connect(":memory:")) as db:
        db.register_project(slug="p", root_path=tmp_path)
        (tmp_path / "app.py").write_text("old")

        async def author(stem, **kwargs):
            return DRAFT.replace("## Scope fence\n- app.py", f"## Scope fence\n- {stem}.py")

        def add(repo, path, branch, start):
            path.mkdir(parents=True, exist_ok=True)
            for source in repo.glob("*.py"):
                (path / source.name).write_text(source.read_text())

        git = GitFake(rev_parse="base", diff_names=[], diff="", worktree_add=add)
        worker = AsyncMock(return_value=p.WorkerHandoffPayload(outcome="already_satisfied", summary="done", rejected_simpler_approach="verified"))
        yield s.UnifiedServe(
            db=db,
            git=git,
            exec_=Mock(spec=ProcessExec),
            worktrees_root=tmp_path / "trees",
            author_fn=author,
            req_review_fn=AsyncMock(return_value=p.RequisitionResult(verdict="approve", summary="yes")),
            implement_fn=worker,
            code_review_fn=AsyncMock(),
        )


def road(serve, stem, **kwargs):
    serve.db.upsert_roadmap_row(project="p", stem=stem, content=f"{stem}.py", milestone="current", **kwargs)


@pytest.mark.asyncio
async def test_author_and_review_state_override_stores_confirmed(serve):
    pid = serve.db.get_project(slug="p")["id"]
    ticket = await p.author_and_review(db=serve.db, git=serve.git, project_id=pid, stem="one", author_fn=serve.author_fn, review_fn=serve.req_review_fn, state="confirmed")
    assert serve.db.get_ticket(ticket_id=ticket["ticket_id"])["state"] == "confirmed"


@pytest.mark.asyncio
async def test_window_and_skips(serve, tmp_path):
    db = serve.db
    db.register_project(slug="other", root_path=tmp_path / "other")
    db.add_impromptu_row(project="other", stem="dep", content="done", state="already_satisfied")
    for name in ["malformed", "reject", "blocked", "one", "conflict", "two", "three", "four", "five"]:
        road(serve, name, depends_on={"blocked": ["other:unknown"], "two": ["other:dep"]}.get(name, ()))
    original = serve.author_fn

    async def author(stem, **kwargs):
        return "broken" if stem == "malformed" else await original(stem=stem)

    serve.author_fn = author
    serve.target_paths_fn = lambda row: ["one.py"] if row["stem"] == "conflict" else [row["content"]]
    serve.req_review_fn.side_effect = [p.RequisitionResult(verdict="rma", reason_code="out-of-scope", summary="no")] + [serve.req_review_fn.return_value] * 5
    await serve.author_frontier()
    serve.req_review_fn.side_effect = None
    # Reject counting failed drafts, ignoring dependencies, or exceeding the window on a second pass.
    assert serve.failed_authors == {("p", "malformed")}
    assert [(t["stem"], t["state"]) for t in db.list_tickets()] == [("one", "confirmed"), ("reject", "rma"), ("three", "confirmed"), ("two", "confirmed")]
    assert await serve.author_frontier() == []
    serve.max_runs = 1
    await serve.step()
    assert [db.get_ticket(ticket_id=i)["stem"] for i in await serve.author_frontier()] == ["four"]
    await serve.run_until_idle()


@pytest.mark.asyncio
@pytest.mark.parametrize("state", ["premise_failed", "incomplete", "escalated"])
async def test_non_merged_terminal_outcomes_persist_state_and_stop_redispatch(serve, state):
    for name in ["one", "two", "three", "four", "five"]:
        road(serve, name)
    serve.max_runs = 1
    worker = serve.execution["implement_fn"]
    worker.side_effect = [worker.return_value.model_copy(update={"outcome": "ok" if state == "escalated" else state})] + [worker.return_value] * 4
    serve.execution["code_review_fn"].return_value = p.ReviewResult(verdict="snag", summary="reject")
    first = await serve.step()
    await asyncio.gather(*serve.flying.values())
    second = await serve.step()
    # A terminal ticket left confirmed would take the next slot and keep the window full.
    assert serve.db.get_ticket(ticket_id=first.dispatched[0])["state"] == state
    assert second.author_ahead_effective == (2 if state == "premise_failed" else 3)
    assert len(second.authored) == (0 if state == "premise_failed" else 1)
    assert [o.stem for o in await serve.run_until_idle()] == ["two", "three", "four", "five"]
    assert serve.effective_author_ahead == 3


@pytest.mark.asyncio
async def test_execute_fileless_ticket_already_satisfied_and_review_guards(serve):
    road(serve, "one")
    (tid,) = await serve.author_frontier()
    for status in ("pending", "needs_refresh", "rma", "snag", "approve"):
        serve.db.set_revision_review_status(ticket_id=tid, rev=1, review_status=status)
        if status in ("pending", "needs_refresh"):
            with pytest.raises(p.PipelineError, match="Revision must be approved"):
                await p.execute_fileless_ticket(ticket_id=tid, **serve.execution)
        else:
            result = await p.execute_fileless_ticket(ticket_id=tid, **serve.execution)
            if status != "approve":
                assert (result.state, result.attempts) == (status, 0)
    # Guard against sending empty diffs through review and merge.
    assert (result.state, result.merged_sha) == ("already_satisfied", None)
    serve.execution["code_review_fn"].assert_not_awaited()
    assert "merge_squash" not in [call[0] for call in serve.git.calls]
    assert serve.db.list_stage_handoffs(ticket_id=tid, stage="checks")[0]["payload"]["passed"]


@pytest.mark.asyncio
async def test_unrelated_upstream_merge_keeps_base_sha_and_skips_refresh(serve):
    road(serve, "one")
    (tid,) = await serve.author_frontier()
    serve.req_review_fn.reset_mock()
    serve.git = GitFake(rev_parse="new", diff_names=["other.py"])
    assert await serve.refresh_revision(tid)
    revision = serve.db.get_ticket_revision(ticket_id=tid)
    assert (revision["base_sha"], revision["review_status"]) == ("base", "approve")
    serve.req_review_fn.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["context", "fence", "repair", "lint", "snag", "rma", "invalid"])
async def test_refresh_before_implement(serve, tmp_path, mode):
    road(serve, "one")
    (tid,) = await serve.author_frontier()
    serve.git = GitFake(rev_parse="new", diff_names=["one.py" if mode == "fence" else "app.py"])
    db = serve.db
    if mode == "context":
        assert await serve.mark_stale_revisions(db.list_projects()[0]["id"]) == [tid]
    if mode == "lint":
        (tmp_path / "app.py").unlink()
        (tmp_path / "new.py").touch()
    if mode in ("repair", "invalid", "rma", "snag"):
        serve.req_review_fn.side_effect = [
            p.RequisitionResult(verdict="snag" if mode == "snag" else "rma", reason_code=None if mode == "snag" else "out-of-scope", summary="bad", findings=[{"reason": "drift"}]),
            serve.req_review_fn.return_value,
        ]
    if mode in ("lint", "repair", "invalid"):
        serve.refresh_rework_fn = AsyncMock(
            return_value=p.ReworkResult(ticket_text="broken" if mode == "invalid" else DRAFT.replace("app.py", "new.py" if mode == "lint" else "app.py"), summary="fixed")
        )
    summary = await serve.step()
    ticket = db.get_ticket(ticket_id=tid)
    worker = serve.execution["implement_fn"]
    if mode in ("snag", "rma", "invalid"):
        # Reject appending a failed revision or dispatching a stale one.
        state = "snag" if mode == "invalid" else mode
        assert (ticket["current_rev"], ticket["state"], db.get_ticket_revision(ticket_id=tid)["review_status"]) == (1, state, state)
        await serve.run_until_idle()
        worker.assert_not_awaited()
    else:
        await asyncio.gather(*serve.flying.values())
        assert summary.refreshed == [tid]
        assert db.get_ticket_revision(ticket_id=tid, rev=1)["review_status"] == "needs_refresh"
        args = worker.await_args.kwargs
        assert (args["ticket"]["state"], args["revision"]["rev"], args["revision"]["base_sha"]) == ("confirmed", 2, "new")
        assert serve.req_review_fn.await_args.kwargs["base_sha"] == "new"
        if mode in ("lint", "repair"):
            assert serve.refresh_rework_fn.await_args.kwargs["findings"]


@pytest.mark.asyncio
async def test_preempt_without_cancelling_and_drain(serve):
    for name in ["one", "two"]:
        road(serve, name)
    serve.max_runs = 1
    entered, release, stop = asyncio.Event(), asyncio.Event(), asyncio.Event()
    worker = serve.execution["implement_fn"]

    async def pause(ticket, **kwargs):
        if ticket["stem"] == "one":
            entered.set()
            await release.wait()
        return worker.return_value

    worker.side_effect = pause
    await serve.step()
    await entered.wait()
    serve.db.add_impromptu_row(project="p", stem="urgent", content="urgent.py")
    summary = await serve.step()
    assert [serve.db.get_ticket(ticket_id=i)["stem"] for i in summary.authored] == ["urgent"]
    release.set()
    assert [o.stem for o in await serve.run_until_idle()] == ["one", "urgent", "two"]
    # Stop during a stage must harvest its result without starting the next ticket.
    road(serve, "three")
    road(serve, "four")

    async def finish(**kwargs):
        stop.set()
        await asyncio.sleep(0)
        return worker.return_value

    worker.side_effect = finish
    assert [o.stem for o in await serve.run(stop)] == ["three"]


@pytest.mark.asyncio
async def test_backfill_respects_waiting_impromptu(serve):
    for name in ["active", "waiter"]:
        serve.db.add_impromptu_row(project="p", stem=name, content="unknown")
    for name in ["blocked", "spare"]:
        road(serve, name)
    serve.target_paths_fn = lambda row: ()
    serve.author_ahead = 4

    async def author(stem, **kwargs):
        paths = {"active": "a", "waiter": "a\n- b", "blocked": "b", "spare": "c"}
        return DRAFT.replace("## Scope fence\n- app.py", "## Scope fence\n- " + paths[stem])

    serve.author_fn = author
    summary = await serve.step()
    assert [serve.db.get_ticket(ticket_id=i)["stem"] for i in summary.dispatched] == ["active", "spare"]
    await serve.run_until_idle()


@pytest.mark.asyncio
@pytest.mark.parametrize("error", [p.PipelineError("Rebase refused"), RuntimeError("worker failed")])
async def test_raised_task_releases_fence_and_drains_peers(serve, error):
    for stem in ("broken", "peer", "next"):
        road(serve, stem)
    serve.target_paths_fn = lambda row: ["broken.py"] if row["stem"] == "next" else [row["content"]]
    stop = asyncio.Event()
    worker = serve.execution["implement_fn"]

    async def implement(ticket, **kwargs):
        if ticket["stem"] == "broken":
            stop.set()
            raise error
        await asyncio.sleep(0)
        return worker.return_value.model_copy(update={"outcome": "ok"})

    worker.side_effect = implement
    serve.execution["code_review_fn"].return_value = p.ReviewResult(verdict="approve", summary="yes")
    serve.git.merge_squash = AsyncMock(return_value="merged-sha")
    await serve.step()
    await stop.wait()
    # Losing the failure or abandoning its peer would drop one of the two outcomes.
    outcomes = await serve.run(stop)
    assert [(o.stem, o.state, o.summary) for o in outcomes] == [("broken", "escalated", str(error)), ("peer", "merged", "yes")]
    # A confirmed failure would be retried, and a leaked reservation would block next.
    assert serve.db.get_ticket(ticket_id=outcomes[0].ticket_id)["state"] == "escalated"
    assert [(o.stem, o.state) for o in await serve.run_until_idle(max_steps=3)] == [("next", "merged")]
