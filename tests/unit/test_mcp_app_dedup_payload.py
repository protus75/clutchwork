# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Unit tests checking that app-only MCP tools return structured payloads with short non-duplicate text, that errors keep their message, and that model-visible tools still return JSON text
# relates: [clutch/mcp.py, clutch/runner.py]
# owner: clutch/mcp.py
# verified: 5ea78701
# hash: 61b21a34fb4ac768648ed90c1e6c783e25eddd41119e11467755e631af0503d7
import json
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from clutch import mcp, runner


@pytest.fixture
def setup_server(tmp_path, monkeypatch):
    server = mcp.ClutchMCPServer(ui_state_path=tmp_path / "state", clock=lambda: datetime(2026, 1, 2, tzinfo=UTC))
    part = SimpleNamespace(model_dump=lambda **kwargs: {"distinct": 42})
    cfg = SimpleNamespace(
        state_dir=tmp_path,
        snapshot_merged_limit=7,
        snapshot_resolved_box_limit=20,
        snapshot_steps_limit=20,
        retro=SimpleNamespace(enabled=True, merges=part, settled=part, spikes=part),
        scheduler=SimpleNamespace(parallel=part),
    )
    checkout = SimpleNamespace(repo=tmp_path, config=cfg, fs=SimpleNamespace(read_bytes=None, size=None), journal=SimpleNamespace(read=lambda: []))
    monkeypatch.setattr(server, "checkout", lambda repo: (checkout, "context"))
    monkeypatch.setattr(mcp, "_read_ui_state", lambda path: {})
    monkeypatch.setattr(mcp.observe, "snapshot", lambda *args, **kwargs: {"rows": ["distinct snapshot"]})
    monkeypatch.setattr(mcp.stats, "collect_stats", AsyncMock(return_value={"distinct": "stats"}))
    monkeypatch.setattr(runner, "submit_verdict", AsyncMock(return_value={"distinct": "verdict"}))
    return server


ARGUMENTS = {
    "clutch_app_ui_state": {"action": "get"},
    "clutch_app_config": {"action": "get"},
    "clutch_app_snapshot": {},
    "clutch_app_stats": {},
    "clutch_app_ticket_confirm": {"stem": "example"},
    "clutch_app_ticket_reject": {"stem": "example"},
}


@pytest.mark.parametrize("name", sorted(ARGUMENTS))
def test_app_success(setup_server, name):
    # Wrong: a newly added app-only tool has no coverage.
    assert set(ARGUMENTS) == {key for key, spec in mcp.TOOLS.items() if spec.visibility == ("app",)}
    result = setup_server.dispatch("tools/call", {"name": name, "arguments": ARGUMENTS[name]})
    expected = {
        "clutch_app_ui_state": {
            "order": ["details", "steps", "tickets", "box", "stats", "settings", "help"],
            "open": {"details": True, "steps": True, "tickets": True, "box": False, "stats": False, "settings": False, "help": False},
            "heights": {},
            "refreshSeconds": 15,
            "statsWindow": "7d",
            "playAction": "drain",
            "historyLimits": {"merged": 20, "resolvedBox": 20, "steps": 20},
            "recentRepos": [],
            "saved": [],
        },
        "clutch_app_config": {"retro": {"enabled": True, "merges": {"distinct": 42}, "settled": {"distinct": 42}, "spikes": {"distinct": 42}}, "scheduler": {"parallel": {"distinct": 42}}},
        "clutch_app_snapshot": {"rows": ["distinct snapshot"]},
        "clutch_app_stats": {"distinct": "stats"},
        "clutch_app_ticket_confirm": {"distinct": "verdict"},
        "clutch_app_ticket_reject": {"distinct": "verdict"},
    }[name]
    # Wrong: lose or replace the structured payload.
    assert result["structuredContent"] == expected
    text = result["content"][0]["text"]
    # Wrong: return empty text, duplicate the payload, or exceed the wire budget.
    assert 0 < len(text.encode()) < 256 and text != json.dumps(expected)


def test_app_error_keeps_message(setup_server, monkeypatch):
    monkeypatch.setattr(setup_server, "call_tool", Mock(side_effect=runner.Refusal("distinct failure", "repair", code="test")))
    result = setup_server.dispatch("tools/call", {"name": "clutch_app_snapshot"})
    # Wrong: replace an error with the success summary.
    assert result["isError"] is True and result["content"][0]["text"] == "distinct failure"


@pytest.mark.parametrize("name, expected", [("clutch_snapshot", {"rows": ["distinct snapshot"]}), ("clutch_stats", {"distinct": "stats"})])
def test_model_text_remains_json(setup_server, name, expected):
    result = setup_server.dispatch("tools/call", {"name": name})
    # Wrong: replace model-visible JSON with an app summary or alter its payload.
    assert result["structuredContent"] == expected and result["content"][0]["text"] == json.dumps(expected)
