# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Checks that two MCP servers and the CLI share one per-user service daemon for project registration and status, with no direct DuckDB access and no files written into either checkout.
# relates: [clutch/__main__.py, clutch/mcp.py, clutch/seams.py]
# owner: engine
# verified: f225d3fd
# hash: e926618a9ee217313c74526a9abce532de194fec80ebcfce11d2981ea270759b
import json
import os
from concurrent.futures import ThreadPoolExecutor

import duckdb

from clutch.__main__ import main
from clutch.mcp import ClutchMCPServer
from clutch.seams import spawn_detached


def test_shared_service(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    env = dict(XDG_RUNTIME_DIR=".", XDG_DATA_HOME=str(tmp_path), XDG_CONFIG_HOME=str(tmp_path))
    repos = [tmp_path / name for name in ("repo_a", "repo_b")]
    for repo in repos:
        repo.mkdir()

    def snapshots():
        return [sorted(p.relative_to(repo) for p in repo.rglob("*")) for repo in repos]

    before = snapshots()

    def forbidden(*args, **kwargs):
        raise AssertionError("direct DuckDB access forbidden in MCP/CLI client")

    monkeypatch.setattr(duckdb, "connect", forbidden)
    pid = None

    def spawn(*args, **kwargs):
        nonlocal pid
        pid = spawn_detached(*args, **kwargs)
        return pid

    servers = [ClutchMCPServer(default_cwd=repo, env=env, spawn=spawn, connect=forbidden) for repo in repos]

    def tool(server, name, **arguments):
        return server.dispatch("tools/call", {"name": "clutch_" + name, "arguments": arguments})["structuredContent"]

    def cli(*args):
        # Catch checkout requirements and failed RPCs.
        assert main(args, env=env, cwd=tmp_path) == 0
        return json.loads(capsys.readouterr().out)

    def register(pair):
        server, repo = pair
        return tool(server, "project_register", slug=repo.name, root_path=str(repo))

    def observe(server):
        return tool(server, "service_status"), tool(server, "service_control", action="ping")

    try:
        # Start once before concurrent registrations to avoid racing daemon launches.
        info = tool(servers[0], "service_control", action="ping", ensure_started=True)
        assert info["pid"] == pid
        with ThreadPoolExecutor(2) as pool:
            projects = list(pool.map(register, zip(servers, repos)))
            # Catch swapped roots and clients seeing only their own registration.
            assert [p["root_path"] for p in projects] == list(map(str, repos))
            expected = dict(service=info, projects=projects, tickets=[])
            assert list(pool.map(observe, servers)) == [(expected, info)] * 2
        # Catch CLI routing to a different registry or daemon.
        assert cli("project", "list") == projects
        assert cli("service", "status") == expected
        assert cli("service", "ping") == info
    finally:
        if pid:
            stopped = cli("service", "stop")
            # The shutdown reply alone does not prove clean process exit.
            assert os.waitpid(pid, 0)[1] == 0
            assert stopped == info
    # Catch checkout bookkeeping in either target.
    assert before == snapshots() == [[], []]
    assert not (tmp_path / "clutch/service.sock").exists()
