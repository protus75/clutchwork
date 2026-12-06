# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Unit tests for the MCP server's state-file writes: writes go through the filesystem seam, an unchanged checkout writes nothing, concurrent updates are serialized under the state lock, and unwritable state paths are tolerated.
# relates: [clutch/mcp.py, tests/config_helpers.py]
# owner: engine
# verified: b6df7535
# hash: 7f719e1b18a339c7f7f0e5697696b69c819935d6bfa83fe509549d350c28dc5f
import json
from concurrent.futures import ThreadPoolExecutor

from clutch import mcp
from tests.config_helpers import VALID


def setup_server(tmp_path):
    roots = [tmp_path / "one", tmp_path / "two"]
    for root in roots:
        (root / "tickets").mkdir(parents=True)
        (root / "config.yaml").write_text(VALID)
    server = mcp.ClutchMCPServer(default_cwd=tmp_path, last_repo_path=tmp_path / "last", ui_state_path=tmp_path / "state", env={})
    return server, roots


def test_atomic_writes_and_noop(tmp_path, monkeypatch):
    server, roots = setup_server(tmp_path)
    writes = []
    original = mcp.LocalFileSystem.write

    def write(fs, path, data):
        writes.append((path, data))
        original(fs, path, data)

    monkeypatch.setattr(mcp.LocalFileSystem, "write", write)
    server.checkout(str(roots[0]))
    assert writes == [(server.last_repo_path, str(roots[0]).encode()), (server.ui_state_path, json.dumps({"recentRepos": [str(roots[0])]}).encode())]
    writes.clear()
    server.checkout(str(roots[0]))
    assert writes == []
    server.call_tool("clutch_app_ui_state", mcp.UiState(action="set", state={"refreshSeconds": 42}))
    assert len(writes) == 1 and writes[0][0] == server.ui_state_path
    assert json.loads(writes[0][1])["refreshSeconds"] == 42


def test_concurrent_state_updates(tmp_path, monkeypatch):
    server, roots = setup_server(tmp_path)
    original_read = mcp._read_ui_state

    def read(path):
        assert server._state_lock.locked()
        return original_read(path)

    monkeypatch.setattr(mcp, "_read_ui_state", read)
    server.checkout(str(roots[0]))
    server.call_tool("clutch_app_ui_state", mcp.UiState(action="set", state={"refreshSeconds": 42}))

    def work(i):
        if i % 3 == 0:
            server.checkout(None)
        elif i % 3 == 1:
            server.checkout(str(roots[1]))
        else:
            server.call_tool("clutch_app_ui_state", mcp.UiState(action="set", state={"playAction": "serve"}))
            return server.call_tool("clutch_app_ui_state", mcp.UiState(action="get"))[0]["refreshSeconds"]

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(work, range(60)))
    assert all(value == 42 for value in results if value is not None)
    assert json.loads(server.ui_state_path.read_text())["refreshSeconds"] == 42
    assert server.default_repo() in roots


def test_unwritable_state_paths(tmp_path):
    server, roots = setup_server(tmp_path)
    blocked = tmp_path / "blocked"
    blocked.mkdir()
    server.last_repo_path = blocked
    server.ui_state_path = blocked
    assert server.checkout(str(roots[0]))[0].repo == roots[0]
    result, _ = server.call_tool("clutch_app_ui_state", mcp.UiState(action="set", state={"refreshSeconds": 42}))
    assert result["refreshSeconds"] == 42
