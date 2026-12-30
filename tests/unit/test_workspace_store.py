"""Workspace files, queue transactions and thin clients."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Unit tests for workspace check-profile detection, registry upsert, queue view render/parse/publish, StateDB impromptu and roadmap row transactions, service dispatch errors, MCP tool proxying and the project add CLI.
# relates: [clutch/__main__.py, clutch/mcp.py, clutch/service.py, clutch/statedb.py, clutch/workspace.py, tests/fakes.py]
# owner: engine
# verified: 2ab3a322
# hash: a5e7c893093177385fb621998fbc0bffe5cb2ce50cb84df7ffd86ea47f4dcb20

from unittest.mock import AsyncMock, Mock

import pytest

from clutch import mcp
from clutch import workspace as ws
from clutch.__main__ import main
from clutch.service import ServiceDispatcher, ServiceError
from clutch.statedb import StateDB, UnknownProjectError, UnknownRowError
from tests.fakes import FakeClock


@pytest.mark.parametrize(
    "files,command",
    [
        ("dev.py pyproject.toml", "uv run pytest"),
        ("pyproject.toml", "uv run pytest"),
        ("package.json pnpm-lock.yaml", "pnpm test"),
        ("package.json", "npm test"),
        ("Cargo.toml", "cargo test"),
        ("go.mod", "go test ./..."),
        ("dev.py", ""),
        ("", ""),
    ],
)
def test_profiles(tmp_path, files, command):
    for name in files.split():
        (tmp_path / name).touch()
    # Catch repository scripts overriding Python detection or triggering it alone.
    assert ws.detect_check_profile(tmp_path) == (dict(test_argv=command.split(), gate_argv=[], env={}) if command else {})


def test_registry(tmp_path):
    path = tmp_path / "workspace.yaml"
    # Missing, invalid YAML and unknown keys must never silently reset the registry.
    for text in (None, "[", "unknown: true"):
        if text:
            path.write_text(text)
        with pytest.raises(ws.WorkspaceError):
            ws.load_workspace(tmp_path)
    path.write_text("max_runs: 9")
    for slug, root in (("a", "one"), ("b", "one"), ("b", "two")):
        entry = ws.ProjectEntry(slug=slug, root_path=str(tmp_path / root))
        ws.upsert_workspace_project(tmp_path, entry)
    # Catch append-only, slug-only, and discarding global settings.
    assert ws.load_workspace(tmp_path) == ws.WorkspaceConfig(max_runs=9, projects=[entry])


@pytest.mark.parametrize("queue", ["roadmap", "impromptu"])
def test_views(tmp_path, queue, monkeypatch):
    calls = []
    replace = ws.os.replace

    def publish(source, target):
        calls.append((ws.Path(source).parent, target))
        replace(source, target)

    monkeypatch.setattr(ws.os, "replace", publish)
    monkeypatch.setattr(ws.os, "fsync", lambda fd: calls.append("sync"))
    row = dict(project_slug="a", stem="done", row_id=8, content="a|b\n&", kind="bug", priority="P0", state="merged", merged_sha="abcdef123", depends_on=["b:base"], runs_before=["next"])
    if queue == "roadmap":
        row.update(owner="me", milestone="Sprint")
    path = tmp_path / f"{queue}.md"
    parse = getattr(ws, "parse_" + queue)
    ws.write_view(tmp_path, queue, [row])
    # Catch a direct write, cross-directory rename or syncing after publication.
    assert calls == ["sync", (tmp_path, path)]
    text = path.read_text()
    # Catch invisible merge state, long SHA and lossy escaping.
    assert "~~done~~" in text and "merged abcdef1 " in text and parse(text) == [dict(row, merged_sha="abcdef1")]
    line = text.splitlines()[-1]
    # Catch missing headers, renamed columns, duplicate numbers and duplicate keys independently.
    for bad in ("", text.replace("Project", "Repo"), text + line.replace("done", "other"), text + line.replace("| 8 ", "| 9 "), text.replace("---", "bad"), text + "bad", text.replace("| 8 ", "| x ")):
        with pytest.raises(ws.WorkspaceError):
            parse(bad)
    path.write_text(text + "manual")
    result = ws.write_view(tmp_path, queue, [])
    # A warning after replacing the file also loses work.
    assert result["status"] == "needs_import" and result["needs_import"] and path.read_text() == text + "manual"


@pytest.fixture
def db(tmp_path):
    with StateDB(tmp_path / "state.duckdb", clock=FakeClock()) as db:
        for slug in ("a", "b"):
            db.register_project(slug=slug, root_path=tmp_path / slug)
        yield db


def test_edges(db):
    db.add_impromptu_row(project="a", stem="base", content="first")
    row = db.add_impromptu_row(project="b", stem="next", content="second", depends_on=["#1", "local"], runs_before=["a:finish"], request_id="once")
    # Catch duplicate appends on retry and qualifying local edges.
    assert db.add_impromptu_row(project="b", stem="next", content="retry", request_id="once") == row and row["depends_on"] == ["a:base", "local"]
    db.order_row(queue="impromptu", project="b", stem="next", priority="P0", depends_on=["new"])
    # Catch ignoring project, appending edges or dropping the other direction.
    assert db.list_impromptu_rows(project="b") == [dict(row, priority="P0", depends_on=["new"], runs_before=["a:finish"])]
    for invalid, error in [("#-2", ValueError), ("#99", UnknownRowError), ("z:task", UnknownProjectError), ("a:", ValueError), ("bad ref", ValueError)]:
        with pytest.raises(error):
            db.order_row(queue="impromptu", row_id=1, depends_on=[invalid])
    for key in ("kind", "content", "stem", "priority"):
        with pytest.raises(ValueError):
            db.add_impromptu_row(**{**dict(project="a", stem="third", content="task"), key: " "})


def test_roadmap(db):
    args = dict(project="a", milestone="M", stem="done", content="first")
    first = db.upsert_roadmap_row(**args, state="merged", merged_sha="abcdef123")
    db.clock.advance(10)
    db.upsert_roadmap_row(**args, owner="changed")
    db.upsert_roadmap_row(**dict(args, stem="pending"))
    db.upsert_roadmap_row(**dict(args, stem="other", milestone="N"))
    db.upsert_roadmap_row(**dict(args, stem="other", project="b"))
    # Catch duplicate insert, reset of created_at or loss of merged state.
    changed = db.list_roadmap_rows()[0]
    assert changed == dict(first, owner="changed", updated_at=changed["updated_at"])
    # Each excluded row fails exactly one filter.
    assert [r["stem"] for r in db.list_roadmap_rows(project="a", milestone="M", include_merged=False)] == ["pending"]
    rows = ws.parse_roadmap(ws.render_roadmap(db.list_roadmap_rows()))
    rows[0]["content"] = "overwrite"
    rows[1]["depends_on"] = ["#4"]
    result = db.import_queue_rows(queue="roadmap", parsed_rows=rows)
    # Catch overwriting settled history or counting every parsed row as changed.
    assert (result["updated"], result["unchanged"], result["rows"][0], result["rows"][1]["depends_on"]) == (1, 3, changed, ["b:other"])
    rows[1]["content"] = "rollback"
    rows[-1]["priority"] = "bad"
    with pytest.raises(ValueError):
        db.import_queue_rows(queue="roadmap", parsed_rows=rows)
    # Catch per-row commits before later validation fails.
    assert db.list_roadmap_rows() == result["rows"]


def test_dispatch(db, tmp_path):
    service = ServiceDispatcher(db, workspace_dir=tmp_path / "workspace")

    def call(method, **params):
        return service.dispatch(dict(id=method + str(params), method=method, params=params))

    row = dict(project="a", stem="sample", content="original")
    call("impromptu.add", **row)
    call("roadmap.upsert", **row, milestone="one")
    call("row.order", queue="roadmap", row_id=1, priority="P2")
    # Catch list routing to the wrong table.
    assert call("roadmap.list")["result"][0]["priority"] == "P2"
    path = service.workspace_dir / "impromptu.md"
    path.write_text(path.read_text().replace("original", "edited") + "| 5 | b | extra | bug | P0 | a:sample | | more |\n")
    # Catch status computed from DB state alone.
    assert call("workspace.status")["result"]["impromptu"]["needs_import"]
    call("workspace.import", queue="impromptu")
    # Catch a forced render without a DB transaction or trusting manual numbering.
    assert [(r["row_id"], r["content"]) for r in call("impromptu.list")["result"]] == [(1, "edited"), (2, "more")]
    # A replay must not force-render over a newer edit that the DB never imported.
    newer = path.read_text().replace("edited", "newer")
    path.write_text(newer)
    replay = call("workspace.import", queue="impromptu")["result"]
    assert replay["render"]["needs_import"] and path.read_text() == newer
    # Catch falling through to INTERNAL_ERROR.
    assert call("impromptu.add", **dict(row, content="duplicate"))["error"]["code"] == "DUPLICATE_ROW"
    assert call("row.order", queue="roadmap", row_id=9)["error"]["code"] == "UNKNOWN_ROW"
    assert call("workspace.import", queue="roadmap", workspace=str(tmp_path / "absent"))["error"]["code"] == "WORKSPACE_ERROR"


@pytest.mark.parametrize(
    "tool,method,args",
    [
        ("impromptu_add", "impromptu.add", dict(project="b", stem="foo", content="task")),
        ("roadmap_row_upsert", "roadmap.upsert", dict(project="a", stem="bar", content="other", milestone="M")),
        ("row_order", "row.order", dict(queue="roadmap", row_id=4, priority="P0")),
        ("workspace_import", "workspace.import", dict(queue="impromptu")),
        ("project_register", "project.register", dict(slug="a", root_path="a")),
        ("project_register", "project.register", dict(slug="b", root_path="b", check_profile={"test_argv": ["test"]})),
    ],
)
def test_proxy(tmp_path, tool, method, args):
    client = AsyncMock()
    client.call.side_effect = ServiceError("failed", code="WORKSPACE_ERROR")
    server = mcp.ClutchMCPServer(service_client=client, default_cwd=tmp_path, env={"XDG_CONFIG_HOME": str(tmp_path)})
    server.checkout = Mock(side_effect=AssertionError)
    name = "clutch_" + tool
    result = server.dispatch("tools/call", dict(name=name, arguments=args))
    # Catch model-only tools, raw exceptions, misrouting and explicit null profiles.
    assert mcp.TOOLS[name].visibility == ("model", "app")
    assert result["isError"] and result["structuredContent"]["code"] == "WORKSPACE_ERROR"
    sent, payload = client.call.call_args.args
    assert sent == method and args.items() <= payload.items() and ("check_profile" in payload) == ("check_profile" in args)


@pytest.mark.parametrize("flag", [True, False])
def test_project(tmp_path, flag):
    root = tmp_path / "demo"
    root.mkdir()
    for file in ("dev.py", "pyproject.toml"):
        (root / file).touch()
    client = AsyncMock()
    client.call.return_value = {"slug": "demo"}
    main(["project", "add", str(root), *(["--workspace", str(tmp_path)] if flag else [])], env={} if flag else {"CLUTCH_WORKSPACE": str(tmp_path)}, service_client=client)
    # Catch sending a profile only to the service or writing it into the checkout.
    assert ws.load_workspace(tmp_path).projects[0].check_profile.test_argv == client.call.call_args.args[1]["check_profile"]["test_argv"] == ["uv", "run", "pytest"]
    assert sorted(p.name for p in root.iterdir()) == ["dev.py", "pyproject.toml"]
