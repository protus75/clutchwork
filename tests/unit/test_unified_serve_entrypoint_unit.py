# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Unit tests for build_unified_serve and its entrypoints: workspace limits and provider routes, env scrubbing, per-stage spec rendering, run-record evidence, provider setup errors, diagnose/rework repair, StateService serve start/stop lifecycle and failure reporting, the service module --serve flag, and CLI/MCP foreground, detach and checkout routing.
# relates: [clutch/__main__.py, clutch/llm.py, clutch/mcp.py, clutch/providers.py, clutch/service.py, clutch/specs/__init__.py, clutch/statedb.py]
# owner: engine
# verified: acd115d4
# hash: 76e97be30500c22aa578c4435de787ac8524c962426adcbdc50feec5c2b457b5
import asyncio
import json
import os
from unittest.mock import AsyncMock, Mock

import duckdb
import pytest

from clutch import __main__ as cli
from clutch import mcp, service
from clutch import unified_serve as unified
from clutch.llm import FakeLLM
from clutch.providers import ProviderSetupError, resolve
from clutch.specs import data_close, data_open
from clutch.statedb import StateDB
from tests.config_fixture import build_config
from tests.git_fake import GitFake
from tests.unit.test_fileless_handoff_store import TEXT

DRAFT = TEXT.replace("- earlier\n## Runs before\n- later", "none").replace("state: confirmed\nsource: human\n", "")
APPROVE = json.dumps(dict(verdict="approve", summary="reviewed", findings=[]))
IMPLEMENT = json.dumps(dict(outcome="ok", summary="changed", surprises="none", dead_ends="tried old path", predicted_vs_actual="shorter", findings=[], second_problems=[dict(summary="other issue")]))


@pytest.fixture
def project(tmp_path, monkeypatch):
    specs = tmp_path / "specs"
    specs.mkdir()
    monkeypatch.setattr(unified, "SPECS_DIR", specs)
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs/host-authoring.md").write_text("guide text")
    for surface, keys in {
        "author": ["request", "guide", "skeletons", "open_tickets", "roadmap_row"],
        "requisition_review": ["ticket", "context"],
        "implement": ["ticket", "context", "retry_findings"],
        "review": ["ticket", "diff"],
        "diagnose": ["ticket", "harvest"],
        "rework": ["ticket", "findings", "supervise"],
    }.items():
        blocks = "\n".join(f"{data_open(k)}\n{{{{{k}}}}}\n{data_close(k)}" for k in keys)
        (specs / f"{surface}.md").write_text(f'---\nllm_surface: {surface}\ntier: high\neffort: low\nversion: "1.0"\n---\n## Role\n## Task\n## Inputs\n{blocks}\n## Output format\n## On-failure\n')
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "app.py").write_text("old value")
    with StateDB(tmp_path / "db", connect=lambda _: duckdb.connect(":memory:")) as db:
        db.register_project(slug="demo", root_path=repo)
        db.add_impromptu_row(project="demo", stem="urgent", content="new name")
        yield db


@pytest.mark.asyncio
async def test_factory(project, tmp_path, monkeypatch):
    (tmp_path / "workspace.yaml").write_text("max_runs: 4\nauthor_ahead: 5\nprovider_routes: {review: [fake, other], author: writer}")

    def checkout(repo, path, branch, start):
        path.mkdir(parents=True)
        (path / "app.py").write_text("in worktree")

    git = GitFake(rev_parse="base", worktree_add=checkout, diff_names=["app.py"], diff="review this diff", merge_squash="1234567abc")
    constructor = Mock(return_value=git)
    monkeypatch.setattr(unified, "Git", constructor)
    stop = asyncio.Event()

    def approve_and_stop(req):
        stop.set()
        return APPROVE

    llm = FakeLLM([json.dumps(dict(stem="urgent", ticket=DRAFT)), APPROVE, IMPLEMENT, approve_and_stop])
    factory = Mock(return_value=llm)
    state = tmp_path / "data"
    loop = unified.build_unified_serve(project, state_dir=state, workspace_dir=tmp_path, llm_factory=factory, env={"VIRTUAL_ENV": "bad", "PYTHONPATH": "bad", "PATH": "tools"})
    # Reject hardcoded limits, leaking the engine environment, and resolving providers at startup.
    assert (loop.max_runs, loop.author_ahead, constructor.call_args.kwargs["env"], loop.execution["env"], factory.call_count) == (4, 5, {"PATH": "tools"}, {"PATH": "tools"}, 0)
    results = await asyncio.wait_for(loop.run(stop), timeout=5)
    # Reject an authored but undispatched ticket, missing squash, or stale Markdown.
    assert ([(r.state, r.merged_sha) for r in results], "merged 1234567" in (tmp_path / "impromptu.md").read_text()) == ([("merged", "1234567abc")], True)
    # Reject a write-capable reviewer, wrong spec metadata, or lost workspace routes.
    assert [(r.surface, r.worktree, r.tier, r.effort, c.kwargs["providers"]) for r, c in zip(llm.requests, factory.call_args_list, strict=True)] == [
        ("author", None, "high", "low", ("writer",)),
        ("requisition_review", None, "high", "low", ()),
        ("implement", state / "worktrees/demo/urgent", "high", "low", ()),
        ("review", None, "high", "low", ("other", "fake")),
    ]
    # Reject placeholders, checkout context in Implement, or reviewing a summary instead of a diff.
    assert all(value in request.rendered for value, request in zip(["new name", "old value", "in worktree", "review this diff"], llm.requests, strict=True))
    record = project.list_stage_handoffs(ticket_id=results[0].ticket_id, stage="run_record")[0]["payload"]
    # Reject discarding the worker's second problem, dead end, or raw evidence.
    assert (record["second_problems"], record["rejected_simpler_approach"], loop.evidence.get_blob(record["evidence_ref"])) == (["other issue"], "tried old path", IMPLEMENT.encode())


@pytest.mark.asyncio
async def test_provider_setup(project, tmp_path, monkeypatch):
    args = dict(project=project.list_projects()[0], stem="urgent", source_kind="impromptu", source_row_id=project.list_impromptu_rows()[0]["row_id"], sibling_stems=[])
    loop = unified.build_unified_serve(project, env={})
    # Reject startup refusal, silently skipping work, or leaking a loader error.
    with pytest.raises(ProviderSetupError, match="config.yaml"):
        await loop.author_fn(**args)
    (tmp_path / "config.yaml").write_text(build_config())
    (tmp_path / "workspace.yaml").write_text("provider_routes: {author: missing}")
    loop = unified.build_unified_serve(project, workspace_dir=tmp_path)
    # Reject silently falling back to the checkout route for an unknown provider.
    with pytest.raises(ProviderSetupError, match="missing"):
        await loop.author_fn(**args)
    (tmp_path / "workspace.yaml").write_text("provider_routes: {author: claude}")
    loop = unified.build_unified_serve(project, workspace_dir=tmp_path, env={"VIRTUAL_ENV": "engine", "PATH": "tools"})
    seen = []

    async def call(llm, req):
        seen.append((resolve(llm._config, req.tier, req.surface).provider.name, llm._cwd, llm._config.state_dir, llm._env))
        return await FakeLLM([json.dumps(dict(stem="other", ticket=DRAFT))]).call(req)

    monkeypatch.setattr(unified.ProviderLLM, "call", call)
    # Reject accepting a mismatched stem and launching in the workspace or with the engine venv.
    with pytest.raises(unified.pipeline.PipelineError, match="urgent"):
        await loop.author_fn(**args)
    assert seen == [("claude", tmp_path / "repo", tmp_path, {"PATH": "tools"})]


@pytest.mark.asyncio
async def test_repair(project):
    llm = FakeLLM(
        [
            json.dumps(dict(verdict="split", lessons=["reduce scope"])),
            json.dumps(dict(action="update", tickets=[dict(stem="urgent", ticket="revised draft")])),
            json.dumps(dict(action="escalate", tickets=[])),
        ]
    )
    loop = unified.build_unified_serve(project, llm_factory=lambda **kw: llm)
    args = dict(ticket=dict(stem="urgent", project_id=project.list_projects()[0]["id"]), revision=dict(spec=dict(markdown="original")))
    diagnosis = await loop.execution["diagnose_fn"](**args, handoffs=[{"issue": "too large"}])
    repair = await loop.execution["rework_fn"](**args, diagnosis=diagnosis.model_dump(mode="json"), handoffs=[])
    # Reject retrying an oversized ticket unchanged or dropping the diagnosis on rework.
    assert (diagnosis.action, repair.ticket_text, "reduce scope" in llm.requests[-1].rendered) == ("rework", "revised draft", True)
    # Reject publishing an empty refresh as an update.
    with pytest.raises(unified.pipeline.PipelineError, match="escalate"):
        await loop.refresh_rework_fn(**args, findings=["drift"])


@pytest.mark.asyncio
async def test_lifecycle(tmp_path):
    drained = []

    async def run(stop):
        await stop.wait()
        await asyncio.sleep(0)
        drained.append(state.db.list_projects()[0]["slug"])

    factory = Mock(return_value=Mock(run=run))
    state = service.StateService(
        tmp_path / "db",
        tmp_path / "socket",
        serve_active=True,
        serve_factory=factory,
        workspace_dir=tmp_path / "ws",
        env={"PATH": "tools"},
        server_factory=AsyncMock(return_value=Mock(wait_closed=AsyncMock())),
        chmod=Mock(),
    )
    state.db.connect = lambda _: duckdb.connect(":memory:")
    await state.start()
    state.db.register_project(slug="live", root_path=tmp_path / "repo")

    async def rpc(method, **params):
        reader = Mock(readline=AsyncMock(side_effect=[json.dumps(dict(id=1, method=method, params=params)), b""]))
        writer = Mock(drain=AsyncMock(), wait_closed=AsyncMock())
        await state._handle_client(reader, writer)
        return json.loads(writer.write.call_args.args[0])["result"]

    running = dict(running=True, pid=os.getpid(), workspace_dir=str(tmp_path / "ws"), error=None)
    # Reject starting only on demand, replacing the loop, or replying before it finishes.
    assert (await rpc("serve.status"), await rpc("serve.start"), factory.call_count, await rpc("serve.stop"), drained.copy()) == (running, running, 1, dict(running, running=False), ["live"])
    await rpc("serve.start", workspace_dir=str(tmp_path / "other"))
    await state.stop()
    # Reject closing DuckDB under a restarted loop or reusing the first workspace.
    assert (drained, state.serve_task.done(), factory.call_args.kwargs) == (["live", "live"], True, dict(workspace_dir=tmp_path / "other", state_dir=tmp_path, env={"PATH": "tools"}))
    # Reject spawning new work after shutdown.
    with pytest.raises(service.ServiceError, match="shutting down"):
        state.start_serve()


@pytest.mark.asyncio
async def test_loop_failure(tmp_path):
    state = service.StateService(tmp_path / "db", tmp_path / "sock", serve_factory=Mock(return_value=Mock(run=AsyncMock(side_effect=ProviderSetupError("no route")))))
    state.dispatcher = Mock()
    state.start_serve()
    await state.serve_task
    # Reject swallowing a provider failure or reporting a dead loop as running.
    assert (state.serve_status()["running"], state.serve_status()["error"]) == (False, "no route")


def test_module_cli(monkeypatch):
    states = []

    async def capture(state):
        states.append(state.serve_active)

    monkeypatch.setattr(service.StateService, "run", capture)
    service.main(["--serve"])
    # Reject dropping the flag when the module constructs its own service.
    assert states == [True]
    # Reject passing serve_active unconditionally or dropping it with HTTP.
    assert [service.main(args, run_service=lambda *a, **kw: kw) for args in ([], ["--serve"], ["--http", "localhost:81", "--serve"])] == [
        {},
        {"serve_active": True},
        {"http_addr": "localhost:81", "serve_active": True},
    ]


@pytest.mark.parametrize("args", [["service", "serve", "--serve", "--workspace", "explicit"], ["engine", "serve", "--workspace", "explicit"], ["engine", "serve"]])
def test_foreground(args, tmp_path):
    runner = AsyncMock()
    env = {"CLUTCH_WORKSPACE": "env", "PATH": "tools", "XDG_DATA_HOME": str(tmp_path)}
    if "--workspace" in args:
        (tmp_path / "config.yaml").write_text("invalid")
    result = cli.main(args, cwd=tmp_path, env=env, service_runner=runner)
    state = runner.call_args.args[0]
    # Reject validating checkout config first, dropping env, or letting env beat --workspace.
    assert (result, state.serve_active, state.workspace_dir, state.env) == (0, True, tmp_path / ("explicit" if "--workspace" in args else "env"), env)


def test_detach_and_mcp(tmp_path, capsys):
    failure = Mock(call=AsyncMock(side_effect=service.ServiceError("locked")))
    # Reject treating a refused workspace launch as a successful detach.
    assert cli.main(["engine", "serve", "--workspace", "ws", "--detach"], cwd=tmp_path, env={}, service_client=failure) == 2
    running = dict(running=True, pid=42)
    client = Mock(call=AsyncMock(return_value=running))
    cli.main(["engine", "serve", "--workspace", "ws", "--detach"], cwd=tmp_path, env={}, service_client=client)
    server = mcp.ClutchMCPServer(default_cwd=tmp_path, last_repo_path=tmp_path / "last", ui_state_path=tmp_path / "ui.json", env={}, service_client=client)
    results = [server.call_tool("clutch_engine_start", mcp.EngineStart(mode="serve", **kw))[0] for kw in ({}, {"workspace": "ws", "repo": "existing"})]
    # Reject a legacy spawn, refusing no repo, losing the response, or failing to autostart.
    assert [json.loads(capsys.readouterr().out), *results] == [running] * 3
    assert [(c.args, c.kwargs) for c in client.call.await_args_list] == [
        (("serve.start", params), {"ensure_started": True}) for params in ({"workspace_dir": str(tmp_path / "ws")}, {}, {"workspace_dir": str(tmp_path / "ws")})
    ]


def test_checkout(tmp_path, monkeypatch):
    (tmp_path / "tickets").mkdir()
    config = tmp_path / "config.yaml"
    config.write_text(build_config())
    env = {"CLUTCH_WORKSPACE": str(tmp_path / "ws")}
    start = Mock(return_value=(101, "serve.out"))
    foreground = AsyncMock(return_value=7)
    monkeypatch.setattr(cli.serve, "serve", foreground)
    monkeypatch.setattr(cli.serve, "start_detached", start)
    server = mcp.ClutchMCPServer(default_cwd=tmp_path, env=env, last_repo_path=tmp_path / "last", ui_state_path=tmp_path / "ui.json")
    cli.main(["engine", "serve", "--detach"], cwd=tmp_path, env=env)
    for mode in ("drain", "serve"):
        server.call_tool("clutch_engine_start", mcp.EngineStart(mode=mode, repo=str(tmp_path)))
    code = cli.main(["engine", "serve"], cwd=tmp_path, env=env)
    config.rename(tmp_path / "custom.yaml")
    explicit = cli.main(["--config", str(tmp_path / "custom.yaml"), "engine", "serve"], cwd=tmp_path, env=env, service_runner=AsyncMock())
    # Reject CLUTCH_WORKSPACE overriding checkout config, --config, or explicit repo.
    assert ([c.args[2] for c in start.call_args_list], code, explicit) == (["serve", "drain", "serve"], 7, 7)
