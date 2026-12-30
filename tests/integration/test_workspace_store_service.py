"""Exercise workspace queue reconciliation over a real service socket."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: End-to-end test of workspace project registration, impromptu/roadmap queue edits, manual view import and view rendering over a real detached service socket, with no client-side DuckDB access and no checkout writes.
# relates: [clutch/__main__.py, clutch/mcp.py, clutch/seams.py, clutch/service.py, clutch/workspace.py]
# owner: engine
# verified: 2ab3a322
# hash: ec0f1cfb5982f78f9102196def815a054b47f8348d2dc5dc62e7c0351cc24f7c

import asyncio
import hashlib
import os

import duckdb

from clutch.__main__ import main
from clutch.mcp import ClutchMCPServer
from clutch.seams import spawn_detached
from clutch.service import ServiceClient, default_socket_path
from clutch.workspace import load_workspace


def test_workspace(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    env = dict(XDG_RUNTIME_DIR=".", XDG_DATA_HOME=str(tmp_path), XDG_CONFIG_HOME=str(tmp_path))
    ws = tmp_path / "workspace"
    repos = [tmp_path / "repo_a", tmp_path / "repo_b"]
    for repo, files in zip(repos, [("dev.py", "pyproject.toml"), ("package.json", "pnpm-lock.yaml")]):
        repo.mkdir()
        for file in files:
            (repo / file).write_text(file)

    def snapshots():
        return [{p.relative_to(repo): p.read_bytes() if p.is_file() else None for p in repo.rglob("*")} for repo in repos]

    before = snapshots()

    def forbidden(*args, **kwargs):
        raise AssertionError("client opened DuckDB")

    monkeypatch.setattr(duckdb, "connect", forbidden)
    pid = None

    def spawn(*args, **kwargs):
        nonlocal pid
        pid = spawn_detached(*args, **kwargs)
        return pid

    server = ClutchMCPServer(env=env, connect=forbidden)
    client = ServiceClient(default_socket_path(env), spawn=forbidden)

    def tool(name, **arguments):
        return server.dispatch("tools/call", dict(name="clutch_" + name, arguments=dict(workspace=str(ws), **arguments)))["structuredContent"]

    def body(queue):
        header, content = (ws / f"{queue}.md").read_bytes().split(b"\n", 1)
        # Catch hashing the header, stale stamps or swapped queue names.
        assert header == f"<!-- clutch:view queue={queue} sha256={hashlib.sha256(content).hexdigest()} -->".encode()
        return content.decode()

    try:
        for repo in repos:
            main(["project", "add", str(repo), "--slug", repo.name.replace("_", "-"), "--workspace", str(ws)], env=env, spawn=spawn)
        # Catch replacing the registry on the second add or copying the first profile.
        assert [(p.slug, p.check_profile.test_argv) for p in load_workspace(ws).projects] == [("repo-a", ["uv", "run", "pytest"]), ("repo-b", ["pnpm", "test"])]
        tool("impromptu_add", project="repo-a", stem="first", content="initial")
        tool("roadmap_row_upsert", project="repo-b", stem="second", content="planned", milestone="Launch", depends_on=["repo-a:first"])
        tool("row_order", queue="roadmap", row_id=1, priority="P0")
        # Catch lost cross-project ordering or stale views.
        assert "P0 | repo-a:first" in body("roadmap")
        assert "initial" in body("impromptu")
        path = ws / "impromptu.md"
        edited = path.read_text().replace("initial", "edited").replace("P1", "P2") + "| 2 | repo-b | manual | bug | P0 | #1 | | extra |\n"
        path.write_text(edited)
        result = tool("impromptu_add", project="repo-a", stem="later", content="concurrent")
        # Catch warning after clobbering the manual appendix.
        assert result["render"]["needs_import"] is True and path.read_text() == edited
        tool("workspace_import", queue="impromptu")
        rows = asyncio.run(client.call("impromptu.list"))
        # Catch substituting the manual #2 for the newly committed #2.
        assert [(r["stem"], r["priority"], r["content"], r["depends_on"]) for r in rows] == [
            ("first", "P2", "edited", []),
            ("later", "P1", "concurrent", []),
            ("manual", "P0", "extra", ["repo-a:first"]),
        ]
        assert "concurrent" in body("impromptu") and not asyncio.run(client.call("workspace.status", dict(workspace=str(ws))))["impromptu"]["needs_import"]
    finally:
        if pid:
            main(["service", "stop"], env=env)
            # Catch a shutdown acknowledgement followed by a crash.
            assert os.waitpid(pid, 0)[1] == 0
    # Catch checkout bookkeeping and manifest rewrites.
    assert snapshots() == before
