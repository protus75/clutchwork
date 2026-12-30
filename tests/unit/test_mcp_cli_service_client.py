# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Unit tests for child_env secret and engine-path stripping, plus the MCP service/project tools and the service/project CLI verbs routing to the right RPCs through a fake service client.
# relates: [clutch/__main__.py, clutch/mcp.py, clutch/providers.py, clutch/service.py]
# owner: engine
# verified: f225d3fd
# hash: 4b0def5932774df16339df8e70387d56ffcc4cfb3ca8784c493171496d490578
import json
from types import SimpleNamespace

import pytest

from clutch import mcp
from clutch.__main__ import main
from clutch.providers import child_env
from clutch.service import ServiceUnavailable


def test_child_env():
    provider = SimpleNamespace(auth="KEY")
    config = SimpleNamespace(providers=[provider], release=SimpleNamespace(pypi_token="TOKEN"))
    env = dict(KEY="secret", TOKEN="release", VIRTUAL_ENV="venv", PYTHONPATH="engine", KEEP="host")
    # Catch inherited engine paths, leaked secrets and dropped host settings.
    assert child_env(env, config) == {"KEEP": "host"}
    # Restoring the serving key must not restore the whole parent environment.
    assert child_env(env, config, provider) == {"KEEP": "host", "KEY": "secret"}


PROJECTS = [{"slug": "alpha", "id": "id-a"}, {"slug": "beta", "id": "id-b"}]
INFO = {"pid": 42}


class Client:
    def __init__(self):
        self.calls = []

    async def ping(self, *, ensure_started):
        self.calls.append(("ping", ensure_started))
        return INFO

    async def call(self, method, params=None, *, ensure_started=True):
        self.calls.append((method, params, ensure_started))
        if method == "project.list":
            return PROJECTS
        if method == "ticket.list":
            return [params or {"all": True}]
        return params or INFO


def test_tools(tmp_path, monkeypatch):
    client = Client()
    server = mcp.ClutchMCPServer(default_cwd=tmp_path, env={"XDG_CONFIG_HOME": str(tmp_path)}, service_client=client)
    monkeypatch.setattr(server, "checkout", lambda repo: pytest.fail("checkout used"))

    def tool(name, **arguments):
        return server.dispatch("tools/call", {"name": "clutch_" + name, "arguments": arguments})

    # Catch app-only visibility or missing tool registrations.
    names = {"clutch_service_control", "clutch_service_status", "clutch_project_register", "clutch_project_list"}
    assert {t["name"]: t["_meta"]["ui"]["visibility"] for t in server.dispatch("tools/list", {})["tools"] if t["name"] in names} == dict.fromkeys(names, ["model", "app"])
    # Catch ignored startup flags and shutdown that starts a service.
    assert tool("service_control", action="ping", ensure_started=True)["structuredContent"] == INFO
    assert tool("service_control", action="shutdown", ensure_started=True)["structuredContent"] == INFO
    # Catch missing registration defaults and a bare list response.
    assert tool("project_register", slug="alpha", root_path=str(tmp_path))["structuredContent"] == dict(slug="alpha", root_path=str(tmp_path), default_branch="main", active=True)
    assert tool("project_list", active_only=True)["structuredContent"] == {"projects": PROJECTS}
    # A slug must select the second project's tickets by ID.
    assert tool("service_status")["structuredContent"] == dict(service=INFO, projects=PROJECTS, tickets=[{"all": True}])
    assert tool("service_status", project="beta", active_only=True)["structuredContent"]["tickets"] == [{"project_id": "id-b"}]
    error = tool("service_status", project="missing")
    # Catch a successful response or a generic repository refusal.
    assert error["isError"] and error["structuredContent"] == dict(
        code="UNKNOWN_PROJECT", message="Unknown project: missing", paved_road="check the per-user service status with clutch service ping and retry"
    )
    # Catch wrong RPCs, omitted filters and a ticket query after refusal.
    assert client.calls == [
        ("ping", True),
        ("shutdown", None, False),
        ("project.register", dict(slug="alpha", root_path=str(tmp_path), default_branch="main", active=True), True),
        ("project.list", {"active_only": True}, True),
        ("ping", None, True),
        ("project.list", {"active_only": False}, True),
        ("ticket.list", {}, True),
        ("ping", None, True),
        ("project.list", {"active_only": True}, True),
        ("ticket.list", {"project_id": "id-b"}, True),
        ("ping", None, True),
        ("project.list", {"active_only": False}, True),
    ]


def test_cli(tmp_path, capsys, monkeypatch):
    client = Client()
    monkeypatch.setattr("clutch.__main__.load_config", lambda *a, **kw: pytest.fail("config loaded"))

    def run(command, expected, code=0):
        result = main(command.split(), cwd=tmp_path, env={}, service_client=client)
        output = capsys.readouterr()
        # Catch swallowed refusals, wrong output streams and incorrect RPC results.
        assert result == code
        if code:
            assert expected in output.err
        elif isinstance(expected, str):
            assert output.out.strip() == expected
        else:
            assert json.loads(output.out) == expected

    run("service ping", INFO)
    run("service ping --start", INFO)
    run("service status", dict(service=INFO, projects=PROJECTS, tickets=[{"all": True}]))
    run("service status --project id-b --active-only", dict(service=INFO, projects=PROJECTS, tickets=[{"project_id": "id-b"}]))
    run("service status --project missing", "Unknown project: missing", 2)
    run("service stop", INFO)
    run(f"project add {tmp_path}/.", dict(slug=tmp_path.name, root_path=str(tmp_path), default_branch="main", active=True))
    run(f"project add {tmp_path} --slug beta --branch dev", dict(slug="beta", root_path=str(tmp_path), default_branch="dev", active=True))
    run("project list --active-only", PROJECTS)
    # Catch unconditional startup, ignored filters and a stop routed to ping.
    assert client.calls[:2] == [("ping", False), ("ping", True)]
    assert client.calls[5:8] == [("ping", None, True), ("project.list", {"active_only": True}, True), ("ticket.list", {"project_id": "id-b"}, True)]
    assert client.calls[-4] == ("shutdown", None, False)
    assert client.calls[-1] == ("project.list", {"active_only": True}, True)

    async def unavailable(*args, **kwargs):
        raise ServiceUnavailable("offline")

    client.call = unavailable
    run("service stop", "service not running")
    run("project list", "offline", 2)
