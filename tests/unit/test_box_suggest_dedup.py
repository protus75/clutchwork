"""Suggestion matching, confirmation and explicit backlog cleanup."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Unit tests for suggestion near-duplicate detection (embedding and BM25 fallback), duplicate recording in the box and StateDB, the `box suggest` CLI dedup flow, duplicate sweeps, and duplicate evidence passed to triage.
# relates: [clutch/__main__.py, clutch/box.py, clutch/index.py, clutch/seams.py, clutch/statedb.py, clutch/triage.py]
# owner: engine
# verified: 36f81378
# hash: 933be747e59135a617bcd34884f62a336ef28e26a1c1f9c84c517390f244cac7

import json
from datetime import UTC, datetime
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

import pytest

from clutch import __main__ as entry
from clutch import box, index, statedb, triage
from clutch.seams import LocalFileSystem


@pytest.fixture
def embedding(tmp_path):
    config = NS(state_dir=tmp_path, index=NS(embed=["embed"]))
    return dict(config=config, root=tmp_path, fs=LocalFileSystem(), exec_=NS(run=AsyncMock(return_value=(0, "[3,4]", ""))), env={})


@pytest.mark.asyncio
async def test_index_helpers(embedding):
    config = embedding["config"]
    config.index.embed = None
    # Wrong: attempting an unconfigured command or ignoring its configured output.
    assert await index.embed_text(text="hello", **embedding) == (None, "embed_unconfigured")
    embedding["exec_"].run.assert_not_awaited()
    config.index.embed = ["embed"]
    assert await index.embed_text(text="hello", **embedding) == ([3, 4], None)
    # Wrong: raw dot product, or accepting invalid norms and truncated pairs.
    assert index.cosine_similarity([1, 1], [1, 1]) == 1
    for other in ([0, 1], [0, 0], [1], [float("inf"), 1], []):
        assert index.cosine_similarity([1, 0], other) == 0
    # Wrong: using unnormalized scores, ignoring case/token boundaries or treating any overlap as exact.
    assert index.bm25_scores("Blue red", ["red-BLUE"]) == [1.0]
    full, two, one, none = index.bm25_scores("blue red green", ["green red blue", "red blue", "red", "orange"])
    assert full == 1 > two > one > none == 0


@pytest.fixture
def inbox(tmp_path):
    return box.Box(tmp_path / "box", LocalFileSystem())


def add(inbox, summary):
    return inbox.enqueue(message_class="suggestion", origin="session", summary=summary)[0]


def test_box_record_duplicate(inbox):
    key = add(inbox, "remember this")
    old = inbox.get(key).model_dump(exclude={"duplicate_count", "duplicate_sources"})
    message = box.Message.model_validate_json(json.dumps(old))
    # Wrong: requiring historical fields or treating the original as a duplicate.
    assert (message.duplicate_count, message.duplicate_sources) == (0, [])
    with pytest.raises(box.BoxError):
        inbox.record_duplicate(key, source=" ")
    with pytest.raises(box.UnknownBoxId):
        inbox.record_duplicate("absent", source="run")
    inbox.record_duplicate(key, source=" first ")
    inbox.record_duplicate(key, source="second")
    # Wrong: overwriting history or returning an unpersisted copy.
    assert (inbox.get(key).duplicate_count, inbox.get(key).duplicate_sources) == (2, ["first", "second"])
    inbox.resolve(key, box.Resolution(kind="ticket", link="task"))
    with pytest.raises(box.BoxError):
        inbox.record_duplicate(key, source="third")


@pytest.mark.asyncio
async def test_find_duplicates(embedding):
    candidate = box.DedupCandidate
    rows = [
        candidate("roadmap", "z", "fast"),
        candidate("impromptu", "b", "beta"),
        candidate("impromptu", "a", "alpha"),
        candidate("roadmap", "a", "other"),
        candidate("impromptu", "skip", "fast"),
        candidate("impromptu", "blank", " "),
    ]
    run = embedding["exec_"].run
    run.side_effect = [(0, v, "") for v in ("[1,0]", "[1,0]", "[4,3]", "[4,3]", "[4,3]")]
    result = await box.find_duplicates("fast", rows, threshold=0.8, exclude=["skip"], limit=3, **embedding)
    # Wrong: input order, lexical before score, strict cutoff, or limiting before sorting.
    assert (result.mode, [(h.kind, h.ref, h.score) for h in result.hits]) == ("embedding", [("roadmap", "z", 1), ("impromptu", "a", 0.8), ("impromptu", "b", 0.8)])
    run.side_effect = None
    run.return_value = (7, "", "")
    fallback = await box.find_duplicates("fast", rows, exclude=["skip"], **embedding)
    # Wrong: swallowing failures, skipping fallback, or including excluded matches.
    assert (fallback.outcome, fallback.mode, fallback.findings, [h.ref for h in fallback.hits]) == ("found", "fulltext", ("embed_failed: exit 7",), ["z"])
    assert (await box.find_duplicates("fast", rows, fts_fallback=False)).outcome == "unconfigured"
    for options in (dict(limit=True), dict(limit=0), dict(limit=51), dict(threshold=-0.1), dict(threshold=1.1)):
        with pytest.raises(ValueError):
            await box.find_duplicates("fast", rows, **options)


@pytest.fixture
def database(tmp_path):
    with statedb.StateDB(":memory:", clock=lambda: datetime(2026, 1, 1, tzinfo=UTC)) as db:
        pid = db.register_project(slug="p", root_path=tmp_path)["id"]
        db.add_suggestion_box_item(box_id="a", project_id=pid, message_class="suggestion", summary="cache results", payload={"other": 7})
        yield db, pid


def decline(db, key):
    db.resolve_suggestion_box_item(box_id=key, state="declined", link="prior", rationale="old", reason_code="stale")


@pytest.mark.asyncio
async def test_statedb_candidates(database, tmp_path):
    db, pid = database
    other = db.register_project(slug="q", root_path=tmp_path / "q")["id"]
    db.add_suggestion_box_item(box_id="b", project_id=other, message_class="suggestion", summary="cache results")
    db.add_suggestion_box_item(box_id="c", project_id=pid, message_class="suggestion", summary="cache results")
    decline(db, "c")
    db.add_impromptu_row(project="q", stem="foreign", content="cache results")
    db.add_impromptu_row(project="p", stem="quick", content="cache results")
    db.add_impromptu_row(project="p", stem="done", content="cache results", state="merged", merged_sha="abc")
    db.upsert_roadmap_row(project="p", milestone="v", stem="plan", content="cache results")
    db.upsert_roadmap_row(project="p", milestone="v", stem="past", content="cache results", state="already_satisfied")
    # Wrong: schema bump, including closed/foreign items, or sorting by insertion.
    assert statedb.SCHEMA_VERSION == 1
    assert [(r["kind"], r["ref"], r["text"]) for r in db.dedup_candidates(project_id=pid)] == [
        ("impromptu", "p:quick", "quick: cache results"),
        ("roadmap", "p:plan", "plan: cache results"),
        ("suggestion_box", "a", "cache results"),
    ]
    # Wrong: only searching pending box messages or dropping include_merged/project_id.
    result = await box.find_statedb_duplicates(db, "cache results", project_id=pid, include_merged=True, limit=10)
    assert {h.ref for h in result.hits} == {"a", "c", "p:quick", "p:plan", "p:done", "p:past"}


def test_statedb_record(database):
    db, _ = database
    record = db.record_suggestion_box_duplicate
    with pytest.raises(ValueError):
        record(box_id="a", source=" ")
    with pytest.raises(statedb.UnknownBoxItemError):
        record(box_id="absent", source="run")
    first = record(box_id="a", source=" one ", request_id="r")
    record(box_id="a", source="two")
    # Wrong: replay returning current response, double increment or replacing payload.
    assert record(box_id="a", source="one", request_id="r") == first
    assert db.get_suggestion_box_item(box_id="a")["payload"] == {"other": 7, "duplicate_count": 2, "duplicate_sources": ["one", "two"]}
    decline(db, "a")
    with pytest.raises(ValueError):
        record(box_id="a", source="three")


def test_suggest_cli(embedding, inbox, monkeypatch, capsys):
    config = embedding["config"]
    run = embedding["exec_"].run
    monkeypatch.setattr(entry, "load_config", lambda *a, **kw: config)
    monkeypatch.setattr(entry, "SubprocessExec", lambda: embedding["exec_"])
    monkeypatch.setattr(entry, "uuid4", lambda: NS(hex="run-id"))

    def cli(*args):
        status = entry.main(["box", "suggest", *args], cwd=config.state_dir, env={})
        return status, capsys.readouterr().out

    config.index.embed = None
    status, out = cli("speed up\nsecond line")
    original = inbox.pending()[0].id
    # Wrong: running an unconfigured embedder or changing legacy output.
    assert (status, out) == (0, f"suggest: filed {original}\n")
    run.assert_not_awaited()
    config.index.embed = ["embed"]
    # Wrong: silent filing, merging or printing multiline summaries.
    run.side_effect = [(0, "[1,0]", ""), (0, "[4,3]", "")]
    assert cli("accelerate", "--threshold", "0.8") == (
        0,
        f"suggest: near-duplicates found (embedding)\n- {original} (score 0.800): speed up\nre-run with --duplicate-of <box_id> to count as a duplicate, or --force to file anyway\n",
    )
    run.side_effect = None
    assert [(m.id, m.duplicate_count) for m in inbox.pending()] == [(original, 0)]
    assert cli("accelerate", "--duplicate-of", original) == (0, f"suggest: counted as duplicate of {original} (count 1)\n")
    assert inbox.get(original).duplicate_sources == ["run-id"]
    # Wrong: continuing to prompt on force, or on failed embedding.
    assert cli("accelerate", "--force") == (0, f"suggest: filed {inbox.pending()[-1].id}\n")
    run.return_value = (9, "", "")
    assert cli("faster") == (0, f"suggest: filed {inbox.pending()[-1].id}\n")
    assert [m.summary for m in inbox.pending()] == ["speed up\nsecond line", "accelerate", "faster"]
    for flags in (["--force", "--duplicate-of", original], ["--threshold", "1.2"], ["--threshold", "-1"]):
        assert cli("new", *flags)[0] == 2


@pytest.mark.asyncio
async def test_suggest_cli_failure(embedding, inbox):
    embedding["exec_"].run.return_value = (8, "", "")
    add(inbox, "existing")
    result = await box.suggest_with_dedup(embedding["root"], journal=None, summary="new", **embedding)
    # Wrong: losing failure evidence or reporting success without a file.
    assert result == box.SuggestOutcome("filed", inbox.pending()[-1].id, True, findings=("embed_failed: exit 8",))


@pytest.mark.asyncio
async def test_sweep(inbox, embedding):
    a, b, c, d = [add(inbox, text) for text in ("left", "right", "middle", "near right")]
    run = embedding["exec_"].run
    run.side_effect = [(0, v, "") for v in ("[1,0]", "[0,1]", "[1,1]", "[3,4]")] * 2
    before = inbox.pending()
    preview = await box.sweep_duplicates(inbox, threshold=0.55, **embedding)
    # Wrong: mutating preview, embedding pairs repeatedly, choosing latest tie or first passing match.
    assert (preview.applied, inbox.pending(), run.await_count) == (0, before, 4)
    assert [(g.canonical_id, g.duplicate_ids) for g in preview.groups] == [(a, (c,)), (b, (d,))]
    result = await box.sweep_duplicates(inbox, threshold=0.55, apply=True, **embedding)
    # Wrong: declining survivors, losing sources or missing the decline reason.
    assert (result.applied, result.groups) == (2, preview.groups)
    assert [(m.id, m.duplicate_count, m.duplicate_sources) for m in inbox.pending()] == [(a, 1, [f"sweep:{c}"]), (b, 1, [f"sweep:{d}"])]
    for dup, target in ((c, a), (d, b)):
        m = inbox.get(dup)
        assert (m.verdict.reason_code, m.resolution.kind, m.resolution.link) == ("already-covered", "declined", f"duplicate-{target}")


@pytest.mark.asyncio
async def test_statedb_sweep(database):
    db, pid = database
    for key in ("b", "c"):
        db.add_suggestion_box_item(box_id=key, project_id=pid, message_class="suggestion", summary="results cache")
    before = db.list_suggestion_box()
    preview = await box.sweep_statedb_duplicates(db)
    # Wrong: mutating preview or grouping duplicates under each other.
    assert (preview, db.list_suggestion_box()) == (box.SweepResult("fulltext", (box.SweepGroup("a", ("b", "c"), (1, 1)),)), before)
    result = await box.sweep_statedb_duplicates(db, apply=True)
    await box.sweep_statedb_duplicates(db, apply=True)
    # Wrong: counting groups instead of messages, recounting closed rows or leaving duplicates pending.
    a, b, c = db.list_suggestion_box()
    assert (result.applied, a["state"], a["payload"]) == (2, "pending", {"other": 7, "duplicate_count": 2, "duplicate_sources": ["sweep:b", "sweep:c"]})
    for row in (b, c):
        assert (row["state"], row["payload"]["resolution"]) == ("declined", dict(kind="declined", link="duplicate-a", rationale="Grouped as duplicate of a", reason_code="already-covered"))


@pytest.mark.asyncio
async def test_triage_duplicate_count(inbox, monkeypatch):
    key = add(inbox, "idea")
    for source in ("run-1", "run-2"):
        inbox.record_duplicate(key, source=source)
    monkeypatch.setattr(triage, "recover_retro_ticket", AsyncMock(return_value=None))
    monkeypatch.setattr(triage, "read_registry", lambda repo: [])
    monkeypatch.setattr(triage, "list_open_tickets", AsyncMock(return_value=""))
    monkeypatch.setattr(triage, "neighbors_block", AsyncMock(return_value="none"))
    monkeypatch.setattr(triage, "render", lambda spec, inputs: inputs["message"])
    checkout = NS(repo=inbox.root, config=NS(routing_default_tier="medium", routing=[]))
    driver = NS(run=AsyncMock(return_value=NS(outcome="failed")))
    await triage._settle_pass(checkout, driver, inbox, NS(meta=NS(effort="medium")), [], 0, ())
    payload = json.loads(driver.run.await_args.args[0].render(None, []))
    # Wrong: sending defaults or dropping duplicate evidence.
    assert (payload["duplicate_count"], payload["duplicate_sources"]) == (2, ["run-1", "run-2"])
