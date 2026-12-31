"""Check downstream triage labels and the project boundary on export."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Tests that training triage export labels Suggestion Box resolutions from project-scoped ticket states in the state DB. It checks read-only and missing-DB handling, and that the DB is read only when triage is exported.
# relates: [clutch/__main__.py, clutch/box.py, clutch/config.py, clutch/evidence/store.py, clutch/redact.py, clutch/statedb.py, clutch/training.py]
# owner: engine
# verified: e40cd099
# hash: 1a13a845d01fa0f188e407a175a798154332e9029319db2f77231e4ef0a2b577

import asyncio
import json
from types import SimpleNamespace as NS
from unittest.mock import Mock

import duckdb
import pytest

from clutch import __main__ as entry
from clutch import training
from clutch.box import Box, Resolution
from clutch.config import TrainingData
from clutch.evidence import store as evidence
from clutch.redact import Redactor
from clutch.statedb import StateDB, default_db_path
from tests.git_fake import GitFake
from tests.unit.test_training_triage_records import Store, export


def populate(path, repo):
    db = StateDB(path).open()
    try:
        for slug, root, state in (("one", repo, "rejected"), ("two", repo / "other", "merged")):
            project = db.register_project(slug=slug, root_path=root)
            db.upsert_ticket(project_id=project["id"], stem="fix-a", source_kind="human", kind="feature", priority="P2", state=state, base_sha="abc", spec={}, fence=[], boundary={})
    finally:
        db.close()


def size(path):
    return path.stat().st_size


def test_project_states(tmp_path):
    path = tmp_path / "state.duckdb"
    populate(path, tmp_path)
    connect = Mock(wraps=duckdb.connect)
    # Reading both roots catches either winner of an unscoped duplicate stem.
    assert training.ticket_states(path, size, tmp_path / "other" / "..", connect) == {"fix-a": "rejected"}
    connect.assert_called_once_with(str(path), read_only=True)
    assert training.ticket_states(path, size, tmp_path / "other") == {"fix-a": "merged"}
    # An unknown root must never inherit the first registered project.
    assert training.ticket_states(path, size, tmp_path / "unknown") == {}


def test_unavailable(tmp_path):
    path = tmp_path / "state.duckdb"
    connect = Mock(side_effect=duckdb.IOException("locked"))
    # Missing files must stop at size, before a connection can create them.
    assert training.ticket_states(path, size, tmp_path, connect) == {}
    connect.assert_not_called()
    assert training.ticket_states(tmp_path, size, tmp_path) == {}
    duckdb.connect(str(path)).close()
    # An incomplete schema fails at query time, a lock at connect time.
    assert training.ticket_states(path, size, tmp_path) == {}
    assert training.ticket_states(path, size, tmp_path, connect) == {}
    connect.assert_called_once_with(str(path), read_only=True)


def resolved(seq, kind, link):
    return NS(seq=seq, status="resolved", resolution=Resolution(kind=kind, link=link))


def test_downstream_labels(tmp_path):
    store = Store()
    states = {"done": "merged", "refused": "rejected", **{s: s for s in ("draft", "confirmed", "snag", "rma", "escalated", "premise_failed", "incomplete", "already_satisfied")}}
    links = [*states, "git-only", "unknown"]
    messages = [resolved(i, "ticket", link) for i, link in enumerate(links, 1)]
    for message in messages:
        store.add(message.seq, '{"verdict":"author"}')
    # Contradict every known state in Git to detect any fallback that ignores a DB row.
    git = GitFake(merged_tickets=[("sha-" + link, link) for link in links[1:-1]], diff="change")
    files, _ = asyncio.run(training.render(store, git, tmp_path, Redactor({}), TrainingData(enabled=True), lambda path: b"", kinds=("triage",), box_messages=messages, ticket_states=states))
    assert [json.loads(line)["label"] for line in files["triage.jsonl"].splitlines()] == ["merged", "negative", *(["neutral"] * 8), "merged", "neutral"]


@pytest.mark.parametrize(
    "verdict,kinds,labels",
    [
        ("author", ["declined", "tombstone"], ["negative", "negative"]),
        ("declined", ["declined", "tombstone", "ticket"], ["merged", "negative", "negative"]),
        ("tombstone", ["declined", "tombstone", "ticket"], ["negative", "merged", "negative"]),
    ],
)
def test_overrides_and_unresolved(verdict, kinds, labels):
    store = Store()
    # Applying link states to overrides or matching non-author verdicts reverses their labels.
    messages = [resolved(i, kind, "refused" if kind == verdict else "done") for i, kind in enumerate(kinds, 1)]
    messages.append(NS(seq=len(messages) + 1, status="pending", resolution=None))
    for seq in range(1, len(messages) + 2):
        store.add(seq, json.dumps({"verdict": verdict}))
    files, _ = export(store, kinds=("triage",), box_messages=messages, ticket_states={"refused": "rejected", "done": "merged"})
    assert [json.loads(line)["label"] for line in files["triage.jsonl"].splitlines()] == [*labels, "neutral", "neutral"]


@pytest.mark.parametrize("present", [True, False])
def test_export(tmp_path, monkeypatch, present):
    env = {"XDG_DATA_HOME": str(tmp_path)}
    path = default_db_path(env)
    if present:
        populate(path, tmp_path)
    config = NS(state_dir=tmp_path / "state", training_data=TrainingData(enabled=True), providers=[], release=NS(pypi_token="TOKEN"))
    store = Store()
    store.add(1, '{"verdict":"author"}')
    monkeypatch.setattr(entry, "load_config", lambda *args, **kwargs: config)
    monkeypatch.setattr(entry, "Git", lambda *args, **kwargs: GitFake())
    monkeypatch.setattr(evidence, "EvidenceStore", lambda *args: store)
    monkeypatch.setattr(Box, "messages", lambda self: [resolved(1, "ticket", "fix-a")])
    reader = Mock(wraps=training.ticket_states)
    render = Mock(wraps=training.render)
    monkeypatch.setattr(training, "ticket_states", reader)
    monkeypatch.setattr(training, "render", render)
    out = tmp_path / "out"
    argv = ["training", "export", "--out", str(out), "--kinds"]
    # Even a discarded database read on implement would contend with the writer.
    assert entry.main([*argv, "implement"], cwd=tmp_path, env=env) == 0
    reader.assert_not_called()
    assert render.call_args.kwargs["ticket_states"] == {}
    # Distinguish refusal, dropping the mapping, and treating every resolution as a merge.
    assert entry.main([*argv, "triage"], cwd=tmp_path, env=env) == 0
    assert render.call_args.kwargs["ticket_states"] == ({"fix-a": "rejected"} if present else {})
    assert json.loads((out / "triage.jsonl").read_bytes())["label"] == ("negative" if present else "neutral")
    assert path.exists() == present
