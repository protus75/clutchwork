"""Detached triage and retro preserve their command and process arguments."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Unit tests checking that detached triage and retro runs, and the idle MCP tools that start them, keep the right command group, IDs, config, environment, PID and output path.
# relates: [clutch/mcp.py, clutch/observe.py, clutch/runner.py, clutch/serve.py, tests/git_fake.py]
# owner: engine
# verified: bac1a4c7
# hash: f07c8292f93a288f30aeefb7e51964b2f54ad281835c72a5f54546e10b34f967

import sys
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from clutch import mcp, observe, runner, serve
from tests.git_fake import GitFake


@pytest.mark.parametrize(("verb", "group", "ids"), [("triage", "box", ["box-a", "box-b"]), ("retro", "engine", [])])
def test_detached_command(monkeypatch, tmp_path, verb, group, ids):
    monkeypatch.setattr(observe, "lock_holder", lambda _: None)
    spawn = Mock(return_value=753)
    config = tmp_path / "chosen.yaml"
    env = {"MARKER": "chosen"}
    result = serve.start_detached(tmp_path, tmp_path / "state", verb, group=group, args=ids, config_path=config, env=env, spawn=spawn)
    # Wrong: use the engine group for triage, omit IDs or the selected config.
    spawn.assert_called_once_with([sys.executable, "-m", "clutch", "--config", str(config), group, verb, *ids], cwd=tmp_path, env=env, output=tmp_path / "state" / f"{verb}.out")
    assert result == (753, tmp_path / "state" / f"{verb}.out")  # Wrong: return another process or output.


@pytest.mark.parametrize(("tool", "verb", "group", "ids"), [("clutch_box_triage", "triage", "box", ["box-a"]), ("clutch_engine_retro", "retro", "engine", [])])
@pytest.mark.parametrize("same_repo", [True, False])
def test_idle_mcp_spawns(monkeypatch, tmp_path, tool, verb, group, ids, same_repo):
    @asynccontextmanager
    async def unlocked(*args, **kwargs):
        yield

    repo = tmp_path if same_repo else tmp_path / "other"
    state = tmp_path / "state"
    config = tmp_path / "chosen.yaml"
    spawn = Mock(return_value=753)
    checkout = SimpleNamespace(config=SimpleNamespace(state_dir=state), fs=SimpleNamespace(read_bytes=None, size=None), repo=repo, git=GitFake(describe="instance"), clock=lambda: None)
    server = mcp.ClutchMCPServer(default_cwd=tmp_path, config_path=config, env={"MARKER": "chosen"}, spawn=spawn)
    monkeypatch.setattr(server, "checkout", lambda _: (checkout, None))
    monkeypatch.setattr(runner, "_locked", unlocked)
    monkeypatch.setattr(observe, "lock_holder", lambda _: None)
    result = server.dispatch("tools/call", {"name": tool, "arguments": {"ids": ids} if ids else {}})
    # Wrong: return an inbox receipt or the wrong output or PID.
    assert result["structuredContent"] == {"started": True, "pid": 753, "output": str(state / f"{verb}.out")}
    # Wrong: use another repository's config, lose the environment, or execute the wrong command.
    spawn.assert_called_once_with(
        [sys.executable, "-m", "clutch", *(["--config", str(config)] if same_repo else []), group, verb, *ids], cwd=repo, env={"MARKER": "chosen"}, output=state / f"{verb}.out"
    )
