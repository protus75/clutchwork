# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Tests that history limits for merged rows, resolved Suggestion Box entries, and steps are applied consistently across config, status rendering, CLI view flags, snapshot building, engine-log reading, and MCP tools.
# relates: [clutch/__main__.py, clutch/box.py, clutch/config.py, clutch/help.py, clutch/mcp.py, clutch/observe.py, clutch/status.py, tests/config_fixture.py]
# owner: engine
# verified: 30e2b606
# hash: cc944958fac0107e5de9def9a8b69847452897e43cd857657f7e3189b1661606
from pathlib import Path

import pytest

from clutch import __main__ as cli
from clutch import mcp
from clutch.config import ConfigError, load_config_text
from clutch.status import Status, bound_status_payload, render
from tests.config_fixture import build_config


def test_config_limits():
    def config(extra):
        return load_config_text(build_config() + extra, path=Path("/config.yaml"), cwd=Path("/"))

    names = ("snapshot_merged_limit", "snapshot_resolved_box_limit", "snapshot_steps_limit")
    assert [getattr(config(""), name) for name in names] == [20, 20, 20]
    for name in names:
        assert getattr(config(f"\n{name}: 0\n"), name) == 0
        with pytest.raises(ConfigError):
            config(f"\n{name}: -1\n")


def test_status_history():
    rows = tuple((f"box-{i}", "suggestion", "declined", f"old-{i}") for i in range(25)) + (("open", "suggestion", "reopened", "pending"),)
    status = Status(merged=tuple(f"m{i}" for i in range(25)), in_flight=(), blocked=(), intake=(), spend_usd=0, box=rows)
    text = render(status)
    assert "old-4" not in text and "old-5" in text and "pending" in text
    assert "25 resolved; showing 20 resolved" in text
    assert "old-0" in render(status, resolved_box_limit=None)
    assert "old-24" not in render(status, resolved_box_limit=0)
    short = render(status, short=True, resolved_box_limit=5)
    assert "Suggestion Box (1 pending, 25 resolved):" in short and "old-24" not in short
    payload = bound_status_payload(status, short=True, merged_limit=None, resolved_box_limit=5)
    assert payload["merged"] == [] and [row[0] for row in payload["box"]] == ["open"]
    assert payload["history"]["resolvedBox"] == {"shown": 0, "total": 25, "limit": 0}
    assert "scorecard" not in payload and "tombstones" not in payload
    assert len(bound_status_payload(status)["merged"]) == 20
    assert len(bound_status_payload(status, merged_limit=None, resolved_box_limit=None)["box"]) == 26


def test_cli_and_mcp_validation():
    parser = cli._parser()
    for name in ("merged", "resolved-box", "steps"):
        for value, expected in [("0", 0), ("3", 3), ("all", "all")]:
            args = parser.parse_args(["view", "snapshot", f"--{name}-limit", value])
            assert getattr(args, name.replace("-", "_") + "_limit") == expected
        for value in ("-1", "bad"):
            with pytest.raises(SystemExit) as exc:
                parser.parse_args(["view", "snapshot", f"--{name}-limit", value])
            assert exc.value.code == 2
    for value, expected in [("0", 0), ("2", 2), ("all", "all")]:
        assert parser.parse_args(["view", "status", "--resolved-box-limit", value]).resolved_box_limit == expected
    for value in ("-1", "invalid"):
        with pytest.raises(SystemExit) as exc:
            parser.parse_args(["view", "status", "--resolved-box-limit", value])
        assert exc.value.code == 2
    with pytest.raises(SystemExit):
        parser.parse_args(["view", "snapshot", "--all-merged"])
    for model in (mcp.Snapshot, mcp.Status):
        for bad in (-1, "bad"):
            with pytest.raises(ValueError):
                model(merged_limit=bad)


def test_snapshot_limits(tmp_path, monkeypatch, capsys):
    from types import SimpleNamespace as NS

    from clutch import observe, status
    from clutch.box import Box
    from clutch.help import TOPICS

    state = tmp_path / "state"
    state.mkdir()
    log = observe.engine_log_path(state)
    log.write_text("ignored")
    events = [{"event": "stage_start", "ts": f"2026-01-01T00:00:{i % 60:02}+00:00", "surface": "implement"} for i in range(4001)]
    read_limits = []

    def read_log(path, limit):
        read_limits.append(limit)
        return events if limit is None else events[-limit:]

    monkeypatch.setattr(observe, "read_lines", read_log)
    messages = [
        NS(
            id=f"b{i}",
            seq=i,
            status="pending" if i in (1, 3) else "resolved",
            resolution=None if i in (1, 3) else NS(kind="declined", link="d"),
            summary=f"s{i}",
            origin="user",
            stage=None,
            reports=0,
            verdict=None,
            reopen=i == 3,
            fixed_failure=None,
            overcorrection_risk=None,
            retro_report_key=None,
            proposed_spec_paths=[],
            test_issue=None,
            proposed_paths=[],
        )
        for i in range(5)
    ]
    monkeypatch.setattr(Box, "messages", lambda self: messages)
    monkeypatch.setattr(Box, "path", lambda self, m: tmp_path / m.id)
    monkeypatch.setattr(status, "project", lambda *a, **k: NS(box=[(m.id, "suggestion", "pending" if m.status == "pending" else "declined", m.summary) for m in messages], verdict_decisions=[]))
    monkeypatch.setattr(observe, "help_payload", lambda: ({key: {"what": key, "text": key} for key in TOPICS}, []))
    monkeypatch.setattr(observe, "journal", lambda *a: [])
    monkeypatch.setattr(observe, "journal_facts", lambda state, history: status.admission_facts(history))
    monkeypatch.setattr(observe, "load_tickets", lambda *a: ({}, {}))
    for name in ("committed_ticket_shas", "commits"):
        monkeypatch.setattr(observe, name, lambda *a: {})
    for name in ("held", "operator_holds"):
        monkeypatch.setattr(observe, name, lambda *a: set())
    monkeypatch.setattr(observe, "lock_holder", lambda *a: None)
    monkeypatch.setattr(observe, "lock_display", lambda *a: ("", None))
    monkeypatch.setattr(observe, "ticket_menu_inputs", lambda *a: ({}, set(), set()))
    monkeypatch.setattr(observe, "row_menu", lambda *a: {})
    monkeypatch.setattr(observe, "load_config", lambda *a, **k: None)
    monkeypatch.setattr(observe, "prompt_pick", lambda cfg, root, stems, ids: {"promptArgs": {"box": ids}})
    monkeypatch.setattr(observe, "extension_fields", lambda root: {})
    ctx = observe.Context(tmp_path, state, tmp_path / "config", None, None, None)
    for limit, expected in [(0, ["b3", "b1"]), (1, ["b4", "b3", "b1"]), (None, ["b4", "b3", "b2", "b1", "b0"])]:
        snap = observe.snapshot(ctx, merged_limit=0, resolved_box_limit=limit, steps_limit=limit)
        assert [row["id"] for row in snap["box"]] == expected
        assert snap["promptArgs"]["box"] == expected
        assert snap["history"]["resolvedBox"] == {"shown": len(expected) - 2, "total": 3, "limit": limit}
        assert snap["history"]["steps"] == {"shown": 4001 if limit is None else limit, "total": 4001 if limit is None else 4000, "limit": limit}
        assert snap["history"]["merged"] == {"shown": 0, "total": 0, "limit": 0}
    observe.snapshot(ctx, steps_limit=20)
    observe.snapshot(ctx, steps_limit=4000)
    observe.snapshot(ctx, steps_limit=4001)
    # Wrong: always read the full log, or truncate a request beyond the window.
    assert read_limits == [4000, 4000, None, 4000, 4000, None]

    # Wrong: cap before CLI dispatch or ignore the requested full history.
    import json

    merged = {f"m{i:02}": {"to": "merged", "ts": f"2026-01-{i + 1:02}T00:00:00+00:00"} for i in range(25)}
    monkeypatch.setattr(observe, "last_bodies", lambda history: merged)
    monkeypatch.setattr(observe, "ticket_menu_inputs", lambda ctx, facts, stems, *a: ({stem: {} for stem in stems}, set(), set()))
    cfg = NS(state_dir=state, providers=[], snapshot_merged_limit=20, snapshot_resolved_box_limit=20, snapshot_steps_limit=20)
    monkeypatch.setattr(cli, "load_config", lambda *a, **kw: cfg)
    monkeypatch.setattr(cli, "_observe_context", lambda *a: ctx)
    monkeypatch.setattr(cli, "Git", lambda *a, **kw: object())
    monkeypatch.setattr(cli, "CommitLock", lambda *a, **kw: object())
    for flags, expected in (([], 20), (["--merged-limit", "all"], 25)):
        assert cli.main(["view", "snapshot", *flags], cwd=tmp_path, env={}) == 0
        payload = json.loads(capsys.readouterr().out)
        assert [row["stem"] for row in payload["rows"]] == [f"m{i:02}" for i in range(24, 24 - expected, -1)]
        assert payload["history"]["merged"] == {"shown": expected, "total": 25, "limit": 20 if not flags else None}


def test_full_log_read(tmp_path):
    import json

    from clutch.observe import read_lines, recent_steps

    path = tmp_path / "engine.log"
    path.write_text("".join(json.dumps({"event": "stage_start", "ts": f"2026-01-01T00:00:{i % 60:02}+00:00", "surface": "implement"}) + "\n" for i in range(4001)))
    assert len(recent_steps(tmp_path, read_lines(path, None), None)) == 4001
    assert len(recent_steps(tmp_path, read_lines(path, None), 2)) == 2


def test_mcp_limits(tmp_path, monkeypatch):
    from types import SimpleNamespace as NS
    from unittest.mock import AsyncMock

    from clutch import __main__ as entry
    from clutch import observe

    cfg = NS(state_dir=tmp_path, snapshot_merged_limit=3, snapshot_resolved_box_limit=4, snapshot_steps_limit=5, evidence=NS(warn_gb=1))
    checkout = NS(repo=tmp_path, config=cfg, fs=NS(read_bytes=None, size=None))
    server = mcp.ClutchMCPServer(default_cwd=tmp_path)
    monkeypatch.setattr(server, "checkout", lambda repo: (checkout, "ctx"))
    calls = []
    monkeypatch.setattr(observe, "snapshot", lambda ctx, **kw: calls.append(kw) or {"rows": []})
    for tool in ("clutch_snapshot", "clutch_app_snapshot"):
        server.dispatch("tools/call", {"name": tool, "arguments": {"merged_limit": "all", "resolved_box_limit": 0, "steps_limit": 7}})
        assert calls[-1] == {"merged_limit": None, "resolved_box_limit": 0, "steps_limit": 7}
        server.dispatch("tools/call", {"name": tool})
        assert calls[-1] == {"merged_limit": 3, "resolved_box_limit": 4, "steps_limit": 5}
        for field in ("merged_limit", "resolved_box_limit", "steps_limit"):
            for bad in (-1, "bad"):
                with pytest.raises(mcp.InvalidParams):
                    server.dispatch("tools/call", {"name": tool, "arguments": {field: bad}})
    rows = tuple((f"b{i}", "suggestion", "declined", f"old{i}") for i in range(25)) + (("pending", "suggestion", "pending", "new"),)
    projection = Status(merged=tuple(f"m{i}" for i in range(25)), in_flight=(), blocked=(), intake=(), spend_usd=0, box=rows)
    monkeypatch.setattr(entry, "_status", AsyncMock(return_value=projection))
    monkeypatch.setattr(mcp, "size_warning", lambda *a: None)

    def call(**kwargs):
        return server.dispatch("tools/call", {"name": "clutch_status", "arguments": kwargs})

    default = call()["structuredContent"]
    assert len(default["merged"]) == 20 and len(default["box"]) == 21
    full = call(merged_limit="all", resolved_box_limit="all")["structuredContent"]
    assert len(full["merged"]) == 25 and len(full["box"]) == 26
    short = call(short=True, merged_limit="all", resolved_box_limit=5)
    assert short["structuredContent"]["merged"] == [] and len(short["structuredContent"]["box"]) == 1
    assert "scorecard" not in short["structuredContent"] and "tombstones" not in short["structuredContent"]
    assert "Suggestion Box (1 pending, 25 resolved):" in short["content"][0]["text"] and "old24" not in short["content"][0]["text"]
