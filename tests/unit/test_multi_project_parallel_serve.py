# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Unit tests for multi-project parallel serve: per-project check locks and post-rebase rechecks, FIFO merge queues and drain on shutdown, cross-project dependency lint (cycles, self-edges, known refs), self-upgrade targets and sequencing, and state-service drain before close.
# relates: [clutch/__main__.py, clutch/pipeline.py, clutch/service.py, clutch/statedb.py, clutch/tickets.py, clutch/unified_serve.py, tests/git_fake.py]
# owner: engine
# verified: 6e840fbf
# hash: 42e1d9fadc47fea1dd652087e772ade3cff84720bc928afe40fa05b46970b8d6
import asyncio
import json
from collections import Counter
from unittest.mock import AsyncMock, Mock, call

import duckdb
import pytest

from clutch import pipeline, tickets
from clutch.__main__ import main
from clutch.service import ServiceError, ServiceUnavailable, StateService, resolve_upgrade_target, upgrade_self
from clutch.statedb import StateDB
from clutch.unified_serve import ProjectMergeQueue, UnifiedServe
from tests.git_fake import GitFake
from tests.unit.test_unified_serve import DRAFT


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with StateDB(tmp_path / "db", connect=lambda _: duckdb.connect(":memory:")) as db:
        for slug in ("proj-a", "proj-b"):
            repo = tmp_path / slug
            repo.mkdir()
            (repo / "app.py").touch()
            db.register_project(slug=slug, root_path=repo, check_profile={"test_argv": ["test"], "gate_argv": ["gate"], "env": {"MODE": "target"}})

        def add(repo, path, branch, start):
            path.mkdir(parents=True)
            (path / "app.py").touch()

        async def author(stem, **kwargs):
            draft = DRAFT.replace("## Scope fence\n- app.py", f"## Scope fence\n- {stem}.py")
            return draft.replace("none", "- proj-a:base-api") if stem in ("consumer", "confirmed") else draft

        yield UnifiedServe(
            db=db,
            git=GitFake(worktree_add=add, rev_parse="base", merge_squash="merged"),
            exec_=AsyncMock(),
            worktrees_root=tmp_path / "trees",
            author_fn=author,
            req_review_fn=AsyncMock(return_value=pipeline.RequisitionResult(verdict="approve", summary="ok")),
            implement_fn=AsyncMock(return_value=pipeline.WorkerHandoffPayload(outcome="ok", summary="done", rejected_simpler_approach="empty")),
            code_review_fn=AsyncMock(return_value=pipeline.ReviewResult(verdict="approve", summary="ok")),
            max_runs=3,
            env={"PATH": "bin", "VIRTUAL_ENV": "engine"},
        )


@pytest.mark.asyncio
async def test_project_checks_and_queued_rebase(workspace):
    serve = workspace
    for slug, stem in [("proj-a", "first"), ("proj-a", "second"), ("proj-b", "third")]:
        serve.db.add_impromptu_row(project=slug, stem=stem, content=stem + ".py")
    active, peak = Counter(), Counter()
    entered = {slug: asyncio.Event() for slug in ("proj-a", "proj-b")}
    trace = []
    rebased = set()
    serve.git.rebase = AsyncMock(side_effect=lambda path, branch: rebased.add(path))
    executor = serve.execution["exec_"]

    async def run(argv, cwd, env, timeout):
        slug = cwd.parent.name
        pid = serve.db.get_project(slug=slug)["id"]
        active[slug] += 1
        peak[slug] = max(peak[slug], active[slug])
        entered[slug].set()
        await entered["proj-b" if slug == "proj-a" else "proj-a"].wait()
        await asyncio.sleep(0)
        trace.append((cwd.name, cwd in rebased, argv, serve.host_command_lock(pid).locked(), env))
        active[slug] -= 1
        return 0, "", ""

    executor.run.side_effect = run
    await serve.author_frontier()
    serve.git.rev_parse = AsyncMock(side_effect=lambda path, ref: "new" if path.name == "proj-a" and ref == "main" else "base")
    async with asyncio.timeout(5):
        results = await serve.run_until_idle()
    # A global lock stalls the barrier, missing locks overlap, stale main alone earns a second check.
    assert peak == {"proj-a": 1, "proj-b": 1}
    assert sorted(trace) == sorted(
        (stem, after, [cmd], True, {"PATH": "bin", "MODE": "target"}) for stem in ("first", "second", "third") for after in ([False] if stem == "third" else [False, True]) for cmd in ("test", "gate")
    )
    assert sorted((r.stem, r.state) for r in results) == [(s, "merged") for s in ("first", "second", "third")]


@pytest.mark.asyncio
async def test_merge_fifo_and_shutdown(workspace):
    first, other, release = asyncio.Event(), asyncio.Event(), asyncio.Event()
    events = []
    kwargs = dict(exec_=object(), env={"key": "value"}, host_command_lock=asyncio.Lock())

    async def merge(name, **received):
        # Dropped or reconstructed arguments break the lock and environment contract.
        assert all(received[k] is v for k, v in kwargs.items())
        events.append(name)
        if name == "first":
            first.set()
            await other.wait()
            await release.wait()
            events.append("finished")
        elif name == "other":
            other.set()
            await first.wait()
        return {"name": name}

    a, b = [workspace.merge_queue(pid) for pid in ("a", "b")]
    a.merge_fn = b.merge_fn = merge
    async with asyncio.timeout(5):
        jobs = [asyncio.create_task(q.submit(name=n, **kwargs)) for q, n in [(a, "first"), (a, "second"), (a, "third"), (b, "other")]]
        await first.wait()
        await other.wait()
        stop = asyncio.Event()
        stop.set()
        draining = asyncio.Event()
        drain = a.drain

        async def observe_drain():
            draining.set()
            await drain()
            events.append("drained")

        a.drain = observe_drain
        shutdown = asyncio.create_task(workspace.run(stop))
        await draining.wait()
        release.set()
        await shutdown
        assert [e for e in events if e != "other"] == ["first", "finished", "second", "third", "drained"]
        assert await asyncio.gather(*jobs) == [{"name": n} for n in ("first", "second", "third", "other")]


@pytest.mark.asyncio
async def test_failed_rebase_gate(workspace):
    workspace.db.add_impromptu_row(project="proj-a", stem="broken", content="broken.py")
    (tid,) = await workspace.author_frontier()
    workspace.git.rev_parse = AsyncMock(side_effect=lambda path, ref: "changed" if ref == "main" else "base")
    workspace.execution["exec_"].run.side_effect = [(rc, "", "") for rc in (0, 0, 0, 1)]
    workspace.git.merge_squash = AsyncMock()
    # A passing test command must not mask a failing post-rebase gate.
    with pytest.raises(pipeline.PipelineError, match="Post-rebase checks failed"):
        await pipeline.execute_fileless_ticket(ticket_id=tid, merge_fn=ProjectMergeQueue("a").submit, **workspace.execution)
    workspace.git.merge_squash.assert_not_awaited()


@pytest.mark.parametrize("section", ["Depends on", "Runs before"])
def test_cross_project_depends_cycle_and_self_edge_rejected(workspace, tmp_path, section):
    db = workspace.db
    a, b = [db.get_project(slug=s)["id"] for s in ("proj-a", "proj-b")]
    for local, remote in [("s", "x"), ("source", "target")]:
        db.upsert_ticket(
            project_id=b,
            stem=remote,
            source_kind="manual",
            kind="feature",
            priority="P1",
            base_sha="base",
            spec={"depends": ["proj-a:" + local], "runs_before": ["proj-a:" + local]},
            fence=[],
            boundary={},
        )
        inventory = pipeline._inventory(db, a)

        def lint(ref):
            text = DRAFT.replace("none", ("- " if section == "Depends on" else "none\n## Runs before\n- ") + ref)
            return tickets.lint_memory(local, text, tmp_path / "proj-a", **inventory)[1]

        # One-letter examples violate STEM. Valid names must fail specifically for the cycle.
        cycle = lint("proj-b:" + remote)
        assert ("does not resolve" if local == "s" else "proj-a:source -> proj-b:target -> proj-a:source") in cycle[-1].message
        assert "itself" in lint("proj-a:" + local)[-1].message


def test_known_refs(workspace, tmp_path):
    refs = ["proj-a:base-api", "proj-a:bad:extra"]

    def lint(ref):
        return tickets.lint_memory("consumer", DRAFT.replace("none", "- " + ref), tmp_path / "proj-b", known_stems=refs)

    # Check storage, membership and syntax independently, even for malformed inventory keys.
    assert lint(refs[0])[0].depends == (refs[0],)
    for ref in ("proj-a:missing", refs[1]):
        assert "does not resolve" in lint(ref)[1][0].message


@pytest.mark.asyncio
async def test_row_and_ticket_dependencies(workspace):
    db = workspace.db
    workspace.execution["exec_"].run.return_value = (0, "", "")
    db.add_impromptu_row(project="proj-a", stem="base-api", content="base-api.py")
    (base,) = await workspace.author_frontier()
    db.add_impromptu_row(project="proj-b", stem="confirmed", content="confirmed.py")
    db.add_impromptu_row(project="proj-b", stem="consumer", content="consumer.py", depends_on=["proj-a:base-api"])
    step = await workspace.step()
    # The spec-only dependency can be authored but cannot take either spare slot.
    assert [db.get_ticket(ticket_id=i)["stem"] for i in step.authored] == ["confirmed"]
    assert step.dispatched == [base]
    assert sorted((r.stem, r.state) for r in await workspace.run_until_idle()) == [(s, "merged") for s in ("base-api", "confirmed", "consumer")]


def test_targets(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert resolve_upgrade_target(" ./ ") == str(tmp_path.resolve())
    assert resolve_upgrade_target("0.8.0") == "clutchwork==0.8.0"
    assert resolve_upgrade_target("clutchwork>=0.8.0") == "clutchwork>=0.8.0"
    for bad in ("./missing-path", " "):
        with pytest.raises(ServiceError, match="path"):
            resolve_upgrade_target(bad)


@pytest.mark.asyncio
async def test_writer_drains_before_close(tmp_path):
    socket = tmp_path / "socket"
    socket.touch()

    async def drain():
        # Early unlink would let the installer race the still-open database.
        assert socket.exists() and service.db._conn is not None
        raise RuntimeError("drained")

    service = StateService(tmp_path / "db", socket, on_drain=drain)
    service.server = Mock(wait_closed=AsyncMock())
    service.db.connect = lambda _: duckdb.connect(":memory:")
    service.db.open()
    with pytest.raises(RuntimeError, match="drained"):
        await service.stop()
    assert service.db._conn is None and not socket.exists()


@pytest.mark.asyncio
async def test_upgrade_waits_for_socket(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    socket = tmp_path / "socket"
    socket.touch()
    client = AsyncMock()
    client.ping.side_effect = [{}, ServiceUnavailable(), ServiceUnavailable(), {"pid": 42}]
    executor = AsyncMock()
    executor.run.return_value = (0, "", "")
    calls = Mock()
    calls.attach_mock(client, "client")
    calls.attach_mock(executor, "installer")

    async def sleep(delay):
        if client.ping.await_count == 2:
            socket.unlink()

    args = dict(source="0.8.0", service_client=client, exec_=executor, env={"PATH": "bin"}, socket_path=socket, sleep=sleep)
    result = await upgrade_self(**args)
    argv = ["uv", "tool", "install", "--force", "--reinstall", "clutchwork==0.8.0"]
    # A closed connection alone is insufficient. Restart only after installation.
    assert calls.mock_calls == [
        call.client.call("shutdown", ensure_started=False),
        *[call.client.ping(ensure_started=False)] * 3,
        call.installer.run(argv, cwd=tmp_path, env={"PATH": "bin"}, timeout=None),
        call.client.ping(ensure_started=True),
    ]
    assert result == dict(status="upgraded", source="0.8.0", target=argv[-1], argv=argv, was_running=True, service={"pid": 42})
    client.ping.side_effect = None
    with pytest.raises(ServiceError, match="Timed out"):
        await upgrade_self(**args, drain_timeout=0)
    executor.run.assert_awaited_once()


def test_upgrade_cli_stopped(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    client = AsyncMock(socket_path=tmp_path / "socket")
    client.call.side_effect = ServiceUnavailable()
    client.ping.return_value = {"pid": 43}
    executor = AsyncMock()
    executor.run.side_effect = [(0, "", ""), (7, "", "install error")]

    def invoke():
        return main(["self", "upgrade", "--from", "0.8.0"], cwd=tmp_path, env={}, service_client=client, exec_=executor)

    # A stopped service still starts on success, but never after an installer failure.
    assert invoke() == 0
    assert json.loads(capsys.readouterr().out)["was_running"] is False
    assert invoke() == 2
    assert "Upgrade failed (exit 7): install error" in capsys.readouterr().err
    client.ping.assert_awaited_once_with(ensure_started=True)


@pytest.mark.asyncio
async def test_service_shutdown_preserves_cross_project_work(tmp_path):
    directory = tmp_path / "workspace"
    socket = tmp_path / "socket"

    bound = asyncio.Event()

    async def bind(handler, path):
        bound.set()
        socket.touch()
        return Mock(wait_closed=AsyncMock())

    def request(method, **params):
        return service.dispatcher.dispatch(dict(id=method + str(params), method=method, params=params))

    async def drain():
        if tid is None:
            return
        params = dict(
            ticket_id=tid,
            attempt_no=1,
            rev=1,
            worktree_path="trees/proj-b/consumer",
            branch_sha="work",
            outcome="ok",
            summary="finished",
            verification_ran=["check"],
            rejected_simpler_approach="unverified",
        )
        request("worker.handoff", **params)
        # Closing the writer before the last handoff would lose the worker's result.
        assert request("handoff.list", ticket_id=tid)["result"][0]["payload"]["summary"] == "finished"

    service = StateService(tmp_path / "db", socket, server_factory=bind, workspace_dir=directory, on_drain=drain)
    service.db.connect = lambda _: duckdb.connect(":memory:")
    tid = None
    task = asyncio.create_task(service.run())
    await bound.wait()
    try:
        for slug in ("proj-a", "proj-b"):
            pid = request("project.register", slug=slug, root_path=str(tmp_path / slug))["result"]["id"]
        # Never write the shared view into either registered checkout.
        assert request("workspace.status", workspace=str(tmp_path / "proj-b"))["error"]["code"] == "WORKSPACE_ERROR"
        request("impromptu.add", project="proj-a", stem="base-api", content="api.py")
        path = directory / "impromptu.md"
        path.write_text(path.read_text() + "| 2 | proj-b | consumer | feature | P1 | proj-a:base-api | | consumer.py |\n")
        # A stale view or a local-only import would lose the qualification on restart.
        assert request("workspace.status")["result"]["impromptu"]["needs_import"]
        request("workspace.import", queue="impromptu")
        assert request("impromptu.list")["result"][1]["depends_on"] == ["proj-a:base-api"]
        tid = request(
            "ticket.upsert",
            project_id=pid,
            stem="consumer",
            source_kind="impromptu",
            source_row_id=2,
            kind="feature",
            priority="P1",
            base_sha="base",
            spec={"depends": ["proj-a:base-api"]},
            fence=["consumer.py"],
            boundary={},
        )["result"]["ticket_id"]
    finally:
        request("shutdown")
        await task
