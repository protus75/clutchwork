# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Unit tests checking that observe.step_session filters records by stem, surface, attempt and run, rejects bad records, and lets the snapshot do bounded start.json reads and call-directory listings.
# relates: [clutch/box.py, clutch/help.py, clutch/observe.py, clutch/status.py, tests/config_fixture.py, tests/unit/test_menu_admission.py]
# owner: clutch/observe.py
# verified: 6ee59073
# hash: 88568734cf40c2b2f3b4893e2e41363ed006395ea3eb685b6d5cc61561967d94
import json
import os
from pathlib import Path
from types import SimpleNamespace as NS
from urllib.parse import quote

from clutch import observe, status
from clutch.box import Box
from clutch.help import TOPICS
from tests.config_fixture import build_config
from tests.unit.test_menu_admission import dispatch_ticket, fake_snapshot_inputs


def record(evidence, stem, surface, attempt, run_seq, call, value, wall="2026-01-01T00:00:01+00:00"):
    directory = evidence / "calls" / quote(f"llm/{stem}/{run_seq}/{surface}/{attempt}/{call}", safe="")
    directory.mkdir(parents=True)
    data = {"stem": stem, "surface": surface, "attempt": attempt, "run_seq": run_seq, "provider": {"name": "codex"}, "native_ids": {"thread_id": value}, "clock": {"wall_start": wall}}
    (directory / "start.json").write_text(json.dumps(data))
    return directory


def test_direct_filter_and_bad_records(tmp_path, monkeypatch):
    evidence = tmp_path / "evidence"
    first = record(evidence, "a", "implement", 2, 3, 1, "older")
    latest = record(evidence, "a", "implement", 2, 3, 2, "tie-winner")
    for stem, surface, attempt, run_seq in [("ab", "implement", 2, 3), ("a", "review", 2, 3), ("a", "implement", 20, 3), ("a", "implement", 2, 30)]:
        record(evidence, stem, surface, attempt, run_seq, 1, "wrong")
    reads = []
    original = Path.read_text

    def read(path, *args, **kwargs):
        if path.name == "start.json":
            reads.append(path.parent)
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", read)
    assert observe.step_session(evidence, "a", "implement", 2, 3) == {"provider": "codex", "id": "tie-winner"}
    assert set(reads) == {first, latest}
    (latest / "start.json").write_text("{")
    (first / "start.json").write_text(json.dumps({"stem": "a", "surface": "implement", "attempt": 2, "run_seq": 3, "clock": {"wall_start": "2026-01-01T00:00:01+00:00"}}))
    assert observe.step_session(evidence, "a", "implement", 2, 3) is None
    (latest / "start.json").unlink()
    assert observe.step_session(evidence, "a", "implement", 2, 3) is None


def test_snapshot_bounded_reads_and_listing(tmp_path, monkeypatch):
    (tmp_path / "config").write_text(build_config())
    state = tmp_path / "state"
    evidence = state / "evidence"
    calls = evidence / "calls"
    for i in range(100):
        record(evidence, f"other{i}", "implement", 1, 1, 1, "unrelated")
    stems = ["active", "finished"]
    specs = [(stems[i % 2], "implement", i + 1, 3) for i in range(5)]
    matching = set()
    for stem, surface, attempt, run_seq in specs:
        for call in (1, 2):
            matching.add(record(evidence, stem, surface, attempt, run_seq, call, f"{stem}-{attempt}-{call}", f"2026-01-01T00:00:0{call}+00:00"))
    tickets = {stem: NS(**{**vars(dispatch_ticket()), "stem": stem}) for stem in stems}
    log = [{"event": "stage_start", "ts": "2026-01-01T00:00:00+00:00", "stem": stem, "surface": surface, "attempt": attempt, "run_seq": run_seq} for stem, surface, attempt, run_seq in specs]
    monkeypatch.setattr(observe, "help_payload", lambda: ({key: {"what": key, "text": key} for key in TOPICS}, []))
    monkeypatch.setattr(Box, "messages", lambda self: [])
    monkeypatch.setattr(observe, "journal", lambda *a: [{"type": "state_transition", "ticket": stem, "body": {"to": "running"}, "ts": "2026-01-01T00:00:00+00:00"} for stem in stems])
    monkeypatch.setattr(observe, "journal_facts", lambda state, history: status.admission_facts(history))
    monkeypatch.setattr(observe, "load_tickets", lambda *a: (tickets, {}))
    monkeypatch.setattr(observe, "uncommitted_tickets", lambda *a: (set(), set()))
    monkeypatch.setattr(observe, "committed_ticket_shas", lambda *a: {})
    monkeypatch.setattr(observe, "commits", lambda *a: {})
    monkeypatch.setattr(observe, "held", lambda *a: set())
    monkeypatch.setattr(observe, "operator_holds", lambda *a: set())
    monkeypatch.setattr(observe, "running_stems", lambda *a: stems)
    monkeypatch.setattr(observe, "lock_holder", lambda *a: None)
    monkeypatch.setattr(observe, "lock_display", lambda *a: ("", None))
    monkeypatch.setattr(observe, "ticket_menu_inputs", fake_snapshot_inputs)
    recent_steps = observe.recent_steps
    monkeypatch.setattr(observe, "recent_steps", lambda *a: recent_steps(state, log, 20))
    reads, listings = [], []
    read_text, glob, iterdir, scandir = Path.read_text, Path.glob, Path.iterdir, os.scandir

    def read(path, *args, **kwargs):
        if path.name == "start.json":
            reads.append(path.parent)
        return read_text(path, *args, **kwargs)

    def spy_glob(path, *args, **kwargs):
        if path == calls:
            listings.append("glob")
        return glob(path, *args, **kwargs)

    def spy_iterdir(path):
        if path == calls:
            listings.append("iterdir")
        return iterdir(path)

    def spy_scandir(path):
        if Path(path) == calls:
            listings.append("scandir")
        return scandir(path)

    monkeypatch.setattr(Path, "read_text", read)
    monkeypatch.setattr(Path, "glob", spy_glob)
    monkeypatch.setattr(Path, "iterdir", spy_iterdir)
    monkeypatch.setattr(os, "scandir", spy_scandir)
    snap = observe.snapshot(observe.Context(tmp_path, state, tmp_path / "config", None, None, None))
    assert set(reads) == matching
    assert len(reads) == 20
    assert listings.count("glob") <= 1 and listings.count("iterdir") <= 1 and listings.count("scandir") <= 1
    assert listings
    assert [(step["session"], step["contextValue"]) for step in snap["steps"]] == [({"provider": "codex", "id": f"{stem}-{attempt}-2"}, "session") for stem, _, attempt, _ in specs]
