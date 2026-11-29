# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Regression probe checking that the clutch_app_snapshot MCP tool returns the full payload only as structuredContent, with a short text summary that does not repeat it
# relates: [clutch/mcp.py]
# owner: clutch/mcp.py
# verified: 6a2c89a7
# hash: bf6e4e87395f2caf4adbf6dbda02bbc63789ff279e445fa40b7b220c40ef274f
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from clutch import mcp


def main():
    payload = {"rows": ["distinct snapshot row" * 6000]}
    root = Path(__file__).resolve().parents[2]
    config = SimpleNamespace(state_dir=root, snapshot_merged_limit=3, snapshot_resolved_box_limit=20, snapshot_steps_limit=20)
    checkout = SimpleNamespace(repo=root, config=config, fs=SimpleNamespace(read_bytes=None, size=None))
    server = mcp.ClutchMCPServer()
    with patch.object(server, "checkout", return_value=(checkout, "context")), patch.object(mcp.observe, "snapshot", return_value=payload):
        result = server.dispatch("tools/call", {"name": "clutch_app_snapshot"})
    text = result["content"][0]["text"]
    return "pass" if result["structuredContent"] == payload and 0 < len(text.encode()) < 256 and text != json.dumps(payload) else "defect"


try:
    outcome = main()
except Exception:
    outcome = "error"
print(json.dumps({"regression_result": outcome}))
raise SystemExit({"pass": 0, "defect": 1, "error": 2}[outcome])
