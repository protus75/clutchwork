# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Unit tests checking that MCP initialize returns the vibe instructions on every transport, that the clutch_prompt and prompts/get routes render vibe/fold templates with host notes and refuse extra stems, and that the Antigravity bootstrap rules stay short.
# relates: [clutch/antigravity.py, clutch/ask.py, clutch/mcp.py, clutch/specs/__init__.py]
# owner: engine
# verified: dfcc05e6
# hash: 82b752f336870d338ef5d294eadf69f0b91563193e6bde7fd744ad06143837ae
import io
import json
from types import SimpleNamespace

import pytest

from clutch import antigravity, ask, mcp, specs


def test_initialize(tmp_path):
    options = dict(default_cwd=tmp_path, last_repo_path=tmp_path / "last", ui_state_path=tmp_path / "ui")
    direct = mcp.ClutchMCPServer(**options).dispatch("initialize", {})
    output = io.StringIO()
    mcp.serve_stdio(stdin=io.StringIO('{"jsonrpc":"2.0","id":1,"method":"initialize"}'), stdout=output, **options)
    # A transport-specific greeting or an incomplete guide would misdirect clients.
    assert direct["instructions"] == json.loads(output.getvalue())["result"]["instructions"] == ask.VIBE_INSTRUCTIONS
    for tool in ("clutch_roadmap_fold", "clutch_impromptu_add", "clutch_prompt", "clutch_open_dashboard"):
        assert tool in ask.VIBE_INSTRUCTIONS


@pytest.mark.parametrize("kind", ["vibe", "fold"])
def test_workflow_prompts(tmp_path, monkeypatch, kind):
    monkeypatch.setattr(ask, "SPECS_DIR", tmp_path)
    (tmp_path / "ask").mkdir()
    for name in ("vibe", "fold"):
        (tmp_path / "ask" / f"{name}.md").write_text(f"guide for {name}")
    server = mcp.ClutchMCPServer(default_cwd=tmp_path, last_repo_path=tmp_path / "last", ui_state_path=tmp_path / "ui")
    expected = f"guide for {kind}"
    # Distinct templates catch a hard-coded kind on either MCP route.
    assert ask.render(kind, "", None, None) == expected
    params = {"name": "clutch_prompt", "arguments": {"kind": kind}}
    assert server.dispatch("tools/call", params)["structuredContent"] == {"text": expected}
    assert server.dispatch("prompts/get", {"name": kind})["messages"][0]["content"]["text"] == expected
    # Bypassing checkout must preserve the no-stem refusal.
    refused = server.dispatch("tools/call", {"name": "clutch_prompt", "arguments": {"kind": kind, "stems": ["extra"]}})
    assert refused["isError"] is True
    assert refused["structuredContent"]["code"] == "invalid_arguments"

    # A blanket checkout bypass would silently discard the host's instructions.
    (tmp_path / "tickets").mkdir()
    cfg = SimpleNamespace(ask_notes="local guidance", state_dir=tmp_path)
    checkout = SimpleNamespace(config=cfg, repo=tmp_path, fs=SimpleNamespace(read_bytes=None, size=None))
    monkeypatch.setattr(server, "checkout", lambda repo: (checkout, None))
    expected += f"\n{specs.data_open('host_notes')}\nlocal guidance\n{specs.data_close('host_notes')}\n"
    assert ask.render(kind, "", cfg, tmp_path) == expected
    assert server.dispatch("tools/call", params)["structuredContent"] == {"text": expected}
    assert server.dispatch("prompts/get", {"name": kind})["messages"][0]["content"]["text"] == expected


def test_bootstrap():
    # Reject a full procedure, missing queue tools or the retired draft rule.
    rules = antigravity.PLUGIN_RULES
    assert len(rules.splitlines()) <= 6
    assert all(tool in rules for tool in ("clutch_roadmap_fold", "clutch_impromptu_add", "clutch_open_dashboard"))
    assert "tickets/<stem>/ticket.md" not in rules
