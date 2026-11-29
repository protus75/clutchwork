# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Checks that the clutch_app_ui_state MCP tool's history limits default to 20, save valid values and fall back to the defaults when the stored values are invalid
# relates: [clutch/mcp.py]
# owner: clutch/mcp.py
# verified: d49e4a7b
# hash: 14f140d5ec131f5d1d54cc5b176ed2f1d396eee38c7b45adc669d83bca7ac3a1
import json

from clutch import mcp


def test_history_limits(tmp_path):
    path = tmp_path / "state.json"
    server = mcp.ClutchMCPServer(default_cwd=tmp_path, ui_state_path=path)

    def call(action, state=None):
        return server.dispatch("tools/call", {"name": "clutch_app_ui_state", "arguments": {"action": action, "state": state or {}}})["structuredContent"]["historyLimits"]

    assert call("get") == {"merged": 20, "resolvedBox": 20, "steps": 20}
    assert call("set", {"historyLimits": {"merged": 0, "resolvedBox": 57, "steps": "all"}}) == {"merged": 0, "resolvedBox": 57, "steps": "all"}
    assert json.loads(path.read_text())["historyLimits"] == {"merged": 0, "resolvedBox": 57, "steps": "all"}
    assert call("get") == {"merged": 0, "resolvedBox": 57, "steps": "all"}
    path.write_text(json.dumps({"historyLimits": {"merged": -1, "resolvedBox": True, "steps": "bad", "unknown": 10}}))
    assert call("get") == {"merged": 20, "resolvedBox": 20, "steps": 20}
