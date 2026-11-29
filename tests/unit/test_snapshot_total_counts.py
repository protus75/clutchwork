# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Checks that observe.snapshot reports merged and Suggestion Box counts across all history while the rows it sends still respect the merged and resolved-box history limits.
# relates: [clutch/box.py, clutch/help.py, clutch/observe.py, clutch/status.py]
# owner: engine
# verified: 22745552
# hash: f478d76ed16b9ee2e5079b6c3f7982693014f19f24e363b24c3ac7750c7589b6
from types import SimpleNamespace as NS

import pytest

from clutch import observe, status
from clutch.box import Box
from clutch.help import TOPICS


@pytest.mark.parametrize(("merged_limit", "box_limit", "merged_shown", "box_shown"), [(0, 0, 0, 1), (2, 1, 2, 2)])
def test_counts_cover_all_history(tmp_path, monkeypatch, merged_limit, box_limit, merged_shown, box_shown):
    events = [dict(v=1, type="state_transition", ts=f"2026-08-0{i + 1}T12:00:00+00:00", ticket=f"merged-{i}", key=None, body={"to": "already_satisfied" if i == 0 else "merged"}) for i in range(5)]
    messages = [
        NS(
            id=f"b{i}",
            seq=i,
            status="pending" if kind is None else "resolved",
            resolution=None if kind is None else NS(kind=kind, link="target"),
            summary=f"s{i}",
            origin="user",
            stage=None,
            reports=0,
            verdict=None,
            reopen=False,
            fixed_failure=None,
            overcorrection_risk=None,
            retro_report_key=None,
            proposed_spec_paths=[],
            test_issue=None,
            proposed_paths=[],
        )
        for i, kind in enumerate((None, "ticket", "ticket", "tombstone", "declined"))
    ]
    monkeypatch.setattr(Box, "messages", lambda self: messages)
    monkeypatch.setattr(Box, "path", lambda self, m: tmp_path / m.id)
    monkeypatch.setattr(status, "project", lambda *a, **k: NS(box=[(m.id, "suggestion", "pending", m.summary) for m in messages], verdict_decisions=[]))
    monkeypatch.setattr(observe, "help_payload", lambda: ({key: {"what": key, "text": key} for key in TOPICS}, []))
    monkeypatch.setattr(observe, "journal", lambda *a: events)
    monkeypatch.setattr(observe, "journal_facts", lambda state, history: status.admission_facts(history))
    monkeypatch.setattr(observe, "load_tickets", lambda *a: ({}, {}))
    for name in ("committed_ticket_shas", "commits"):
        monkeypatch.setattr(observe, name, lambda *a: {})
    for name in ("held", "operator_holds"):
        monkeypatch.setattr(observe, name, lambda *a: set())
    monkeypatch.setattr(observe, "running_stems", lambda *a: [])
    monkeypatch.setattr(observe, "lock_holder", lambda *a: None)
    monkeypatch.setattr(observe, "lock_display", lambda *a: ("", None))
    monkeypatch.setattr(observe, "ticket_menu_inputs", lambda ctx, facts, stems, *a: ({stem: {} for stem in stems}, set(), set()))
    monkeypatch.setattr(observe, "row_menu", lambda *a: {})
    monkeypatch.setattr(observe, "load_config", lambda *a, **k: None)
    monkeypatch.setattr(observe, "prompt_pick", lambda *a: {})
    monkeypatch.setattr(observe, "extension_fields", lambda root: {})
    ctx = observe.Context(tmp_path, tmp_path / "state", tmp_path / "config", None, None, None)

    snap = observe.snapshot(ctx, merged_limit=merged_limit, resolved_box_limit=box_limit)

    # Wrong: count only rows that survive each history limit.
    assert snap["counts"] == {"blocked": 0, "queued": 0, "running": 0, "merged": 5}
    assert snap["boxCounts"] == {"pending": 1, "author": 2, "tombstone": 1, "declined": 1}
    # Wrong: transmit all history instead of respecting the limits.
    assert len([row for row in snap["rows"] if row["section"] == "merged"]) == merged_shown
    assert len(snap["box"]) == box_shown
    assert snap["history"]["merged"]["shown"] == merged_shown
