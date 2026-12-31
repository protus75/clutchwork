"""Triage evaluation against downstream outcomes and read-only CLI replay."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Tests triage-surface training evaluation: verdict agreement scored against merged and negative outcome labels, how invalid verdicts are counted, rejection of unsupported surfaces, and a read-only `clutch training eval` CLI replay over held-out triage records.
# relates: [clutch/__main__.py, clutch/box.py, clutch/config.py, clutch/evidence/store.py, clutch/llm.py, clutch/seams.py, clutch/statedb.py]
# owner: engine
# verified: 24f6b5f6
# hash: 40c7667f363bce3393412a2e4cdb79add34b4cdf258f29cfb8f1a3caff651cc0

import asyncio
import json
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock

import pytest

from clutch import __main__ as entry
from clutch import training
from clutch.box import BOX_DIR, Box, Resolution
from clutch.config import TrainingData
from clutch.evidence import store as evidence
from clutch.llm import FakeLLM, LLMRequest
from clutch.seams import LocalFileSystem
from clutch.statedb import StateDB, default_db_path
from tests.git_fake import GitFake
from tests.unit.test_training_eval import Store as ReviewStore
from tests.unit.test_training_triage_records import Store

VERDICTS = ("author", "tombstone", "declined")
AUTHOR = '{"verdict":"author"}'


def record(label, answer, prompt="prompt"):
    return {"label": label, "messages": [{"content": prompt}, {"content": answer}]}


@pytest.mark.parametrize("label", ["merged", "negative"])
@pytest.mark.parametrize("recorded", VERDICTS)
@pytest.mark.parametrize("candidate", VERDICTS)
def test_agreement(label, recorded, candidate):
    answer = json.dumps({"verdict": recorded})
    reply = json.dumps({"verdict": candidate})
    llm = FakeLLM([f"```json\n{reply}\n```"])
    counts = asyncio.run(training.evaluate([record(label, f"```json\n{answer}\n```")], llm, "low", surface="triage"))
    # Reject unconditional matches on negative labels and credit for any valid verdict on merged labels.
    agrees = recorded == candidate if label == "merged" else recorded != candidate
    assert counts == dict(total=1, agree=int(agrees), disagree=int(not agrees), unparsed=0, agreement=float(agrees))


@pytest.mark.parametrize("invalid", ["bad", "[]", "{}", '{"verdict":"approve"}', '{"verdict":"snag"}', '{"verdict":"rma"}'])
def test_invalid_verdicts(invalid):
    records = [record("merged", AUTHOR, "first"), record("neutral", AUTHOR), record("merged", invalid), record("negative", AUTHOR, "last")]
    llm = FakeLLM([AUTHOR, invalid])
    counts = asyncio.run(training.evaluate(records, llm, "max", surface="triage"))
    # Reject replaying skipped prompts, numbering by input position, or losing the requested route.
    assert llm.requests == [LLMRequest(surface="triage", rendered=prompt, tier="max", effort="medium", subject=f"eval-{i}", worktree=None) for i, prompt in enumerate(("first", "last"), 1)]
    # Reject crediting an invalid difference on a negative label or dropping it from the denominator.
    assert counts == dict(total=2, agree=1, disagree=0, unparsed=1, agreement=0.5)


def test_unsupported_surface():
    # Reject silent review fallback even before the first record.
    with pytest.raises(ValueError, match="unsupported eval surface: unknown"):
        asyncio.run(training.evaluate([], FakeLLM([]), "low", surface="unknown"))


@pytest.fixture
def replay(tmp_path, monkeypatch):
    config = NS(state_dir=tmp_path / "state", training_data=TrainingData(enabled=True), providers=[], release=NS(pypi_token="TOKEN"), drain=NS(max_ticket_minutes=10), circuit_breaker=NS())
    monkeypatch.setattr(entry, "load_config", lambda *args, **kwargs: config)
    monkeypatch.setattr(entry, "Git", lambda *args, **kwargs: GitFake())
    session = NS(close=AsyncMock())
    monkeypatch.setattr(entry, "build_control", lambda checkout: NS(providers=session))
    env = {"XDG_DATA_HOME": str(tmp_path)}

    def run(route, stem, store, replies):
        monkeypatch.setattr(evidence, "EvidenceStore", lambda *args: store)
        llm = FakeLLM(replies)
        llm.preflight = AsyncMock(return_value=[])
        monkeypatch.setattr(entry, "ProviderLLM", lambda *args, **kwargs: llm)
        path = tmp_path / "holdout.txt"
        path.write_text(stem + "\n")

        def snapshot():
            return {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}

        before = snapshot()
        code = entry.main(["training", "eval", "--route", route, "--holdout", str(path)], cwd=tmp_path, env=env)
        # Reject journal, evidence, log or database changes and leaked sessions on either exit.
        assert snapshot() == before
        session.close.assert_awaited_once()
        return code

    return run, config.state_dir, default_db_path(env)


@pytest.mark.parametrize(
    "tier,stem,states,replies,expected_code,report",
    [
        ("high", "triage", ["rejected", "merged"], ['{"verdict":"declined"}', AUTHOR], 0, "total: 2, agree: 2, disagree: 0, unparsed: 0, agreement: 100.00%"),
        ("medium", "triage", ["rejected"], [AUTHOR], 0, "total: 1, agree: 0, disagree: 1, unparsed: 0, agreement: 0.00%"),
        ("low", "other", ["merged"], [], 2, "total: 0, agree: 0, disagree: 0, unparsed: 0, agreement: 0.00%"),
        ("medium", "triage", ["confirmed"], [], 2, "total: 0, agree: 0, disagree: 0, unparsed: 0, agreement: 0.00%"),
        ("max", "triage", ["merged"], ["invalid"], 2, "total: 1, agree: 0, disagree: 0, unparsed: 1, agreement: 0.00%"),
    ],
)
def test_triage_cli(tmp_path, replay, capsys, tier, stem, states, replies, expected_code, report):
    run, state_dir, path = replay
    store = Store()
    box = Box(state_dir / BOX_DIR, LocalFileSystem())
    db = StateDB(path).open()
    try:
        project = db.register_project(slug="one", root_path=tmp_path)
        for seq, state in enumerate(states, 1):
            link = f"fix-{state}"
            db.upsert_ticket(project_id=project["id"], stem=link, source_kind="human", kind="feature", priority="P2", state=state, base_sha="abc", spec={}, fence=[], boundary={})
            message_id, _ = box.enqueue(message_class="suggestion", origin="session", summary=link)
            box.resolve(message_id, Resolution(kind="ticket", link=link))
            store.add(seq, AUTHOR)
    finally:
        db.close()
    code = run(f"{tier}/triage", stem, store, replies)
    output = capsys.readouterr()
    # Reject treating every authored ticket as merged, ignoring holdout selection or suppressing empty reports.
    assert output.out == report + "\n"
    # Reject success on empty/unparsed reports or reuse of the review recovery message.
    refusal = "clutch training: no held-out triage record was scored -- run training export with --kinds triage and --holdout PCT, then pass its holdout.txt\n"
    assert (code, output.err) == ((0, "") if expected_code == 0 else (2, refusal))


def test_review_avoids_triage_reads(replay, monkeypatch):
    run, _, _ = replay
    reader = Mock(return_value={})
    messages = Mock(return_value=[])
    monkeypatch.setattr(training, "ticket_states", reader)
    monkeypatch.setattr(Box, "messages", messages)
    # Reject refusing a valid review or fetching either unused source even if its result is discarded.
    assert run("medium/review", "a", ReviewStore(), ['{"verdict":"snag"}']) == 0
    reader.assert_not_called()
    messages.assert_not_called()
