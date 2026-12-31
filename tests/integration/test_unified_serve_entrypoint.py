# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: End-to-end test that MCP engine_start, `engine serve` and `service serve --serve` run the unified serve loop inside the state service: an impromptu row and a roadmap row are authored, implemented, reviewed and squash-merged in priority order, the Markdown views are refreshed, and stop waits for the in-flight merge to finish.
# relates: [clutch/__main__.py, clutch/git.py, clutch/llm.py, clutch/mcp.py, clutch/seams.py, clutch/service.py, clutch/statedb.py, clutch/unified_serve.py]
# owner: engine
# verified: 0ed84c10
# hash: 4798b74ef55355197ce23fae79499e3ae44554babac3624ed99282dd7b12774a
import asyncio
import json
import os
from functools import partial

import pytest

from clutch import service
from clutch.__main__ import main
from clutch.git import Git
from clutch.llm import FakeLLM
from clutch.mcp import ClutchMCPServer
from clutch.seams import SubprocessExec
from clutch.statedb import default_db_path
from clutch.unified_serve import build_unified_serve
from tests.unit.test_unified_serve_entrypoint_unit import APPROVE, DRAFT, IMPLEMENT


@pytest.mark.parametrize("entry", ["mcp", "engine", "service"])
def test_workspace_serve(tmp_path, entry):
    repo = tmp_path / "target"
    repo.mkdir()
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "workspace.yaml").write_text("max_runs: 1\nauthor_ahead: 1\n")
    env = dict(
        PATH=os.environ["PATH"],
        HOME=str(tmp_path),
        XDG_DATA_HOME=str(tmp_path),
        XDG_RUNTIME_DIR=".",
        XDG_CONFIG_HOME=str(tmp_path),
        GIT_CONFIG_NOSYSTEM="1",
        GIT_AUTHOR_NAME="Worker",
        GIT_AUTHOR_EMAIL="worker@example.org",
        GIT_COMMITTER_NAME="Engine",
        GIT_COMMITTER_EMAIL="engine@example.org",
    )
    git = Git(SubprocessExec(), env=env, timeout=30)
    client = service.ServiceClient(service.default_socket_path(env), db_path=default_db_path(env))
    server = ClutchMCPServer(default_cwd=tmp_path, env=env, service_client=client)

    async def tool(name, **arguments):
        reply = await asyncio.to_thread(server.dispatch, "tools/call", dict(name="clutch_" + name, arguments=arguments))
        return reply["structuredContent"]

    async def seed():
        await git.init(repo, branch="main")
        (repo / "app.py").write_text("original\n")
        await git.add(repo, ["app.py"])
        base = await git.commit(repo, "initial")
        state = service.StateService(client.db_path, client.socket_path, env=env)
        await state.start()
        try:
            await tool("project_register", slug="demo", root_path=str(repo))
            await tool("roadmap_row_upsert", project="demo", workspace=str(workspace), stem="planned", milestone="current", content="planned change", priority="P0")
            await tool("impromptu_add", project="demo", workspace=str(workspace), stem="urgent", content="urgent change", priority="P3")
        finally:
            await state.stop()
        return base

    base = asyncio.run(seed())

    async def exercise(state):
        reviewed = asyncio.Event()
        subjects = set()

        class Worker:
            async def call(self, req):
                text = APPROVE
                if req.surface == "author":
                    text = json.dumps(dict(stem=req.subject, ticket=DRAFT))
                if req.surface == "implement":
                    (req.worktree / "app.py").write_text(req.subject + "\n")
                    await git.add(req.worktree, ["app.py"])
                    await git.commit(req.worktree, "worker")
                    text = IMPLEMENT
                if req.surface == "review":
                    subjects.add(req.subject)
                    if subjects == {"urgent", "planned"}:
                        reviewed.set()
                return await FakeLLM([text]).call(req)

        state.serve_factory = partial(build_unified_serve, llm_factory=lambda **kwargs: Worker())
        await state.start()
        try:
            started = await tool("engine_start", mode="serve", workspace=str(workspace)) if entry == "mcp" else await client.call("serve.status")
            # Reject launching a separate checkout daemon or leaving the writer idle.
            assert started == dict(running=True, pid=os.getpid(), workspace_dir=str(workspace), error=None)
            await asyncio.wait_for(reviewed.wait(), timeout=15)
            stopped = await client.call("serve.stop", ensure_started=False)
            # Reject acknowledging stop with the final merge still in flight.
            assert (stopped, state.serve_task.done()) == (dict(started, running=False), True)
            urgent, planned = [(await client.call(queue + ".list"))[0] for queue in ("impromptu", "roadmap")]
            a, b = urgent["merged_sha"], planned["merged_sha"]
            # Reject settlement of only the ticket, any extra worker commit, or roadmap priority beating impromptu.
            assert (urgent["state"], planned["state"], await git.merged_tickets(repo), [await git.rev_parse(repo, f"main~{i}") for i in range(3)]) == (
                "merged",
                "merged",
                [(a, "demo:urgent"), (b, "demo:planned")],
                [b, a, base],
            )
            # Reject stale views, swapping the two queue SHAs, or writing tickets to the target.
            assert (f"merged {a[:7]}" in (workspace / "impromptu.md").read_text(), f"merged {b[:7]}" in (workspace / "roadmap.md").read_text(), set(repo.iterdir())) == (
                True,
                True,
                {repo / ".git", repo / "app.py"},
            )
            await asyncio.to_thread(main, ["service", "stop"], env=env, service_client=client)
            # Reject a service stop that only stops dispatch.
            assert state.stopping.is_set()
        finally:
            await state.stop()

    if entry == "mcp":
        asyncio.run(exercise(service.StateService(client.db_path, client.socket_path, env=env)))
    else:
        args = [entry, "serve", "--workspace", str(workspace)]
        if entry == "service":
            args.append("--serve")
        # Reject CLI refusal before entering the service runner.
        assert main(args, env=env, cwd=tmp_path, service_runner=exercise) == 0
