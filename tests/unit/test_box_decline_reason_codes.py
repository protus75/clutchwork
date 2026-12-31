# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Tests the closed decline reason-code vocabulary across box records, triage and requisition replies, StateDB suggestion-box mutations, verdicts and decline reason counts.
# relates: [clutch/box.py, clutch/pipeline.py, clutch/requisition.py, clutch/statedb.py, clutch/triage.py, tests/loop_helpers.py, tests/stage_replies.py]
# owner: engine
# verified: 82b501a7
# hash: e8e6c71d7ba9ca2975d0eda5b4bec787d9d6100a76bb3f3cfeacf4d0cc377be8
import json
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from pydantic import ValidationError

from clutch import requisition, triage
from clutch.box import DECLINE_REASON_CODES, DecisionRecord, Message, Verdict, parse_record, render_record
from clutch.pipeline import RequisitionResult, author_and_review
from clutch.statedb import DuplicateRowError, StateDB, UnknownBoxItemError, UnknownProjectError
from tests.loop_helpers import reply as triage_reply
from tests.stage_replies import requisition_reply
from tests.unit.test_fileless_pipeline import Rig
from tests.unit.test_triage_prompt_bound import SPEC

FINDINGS = [{"code": "scope", "message": "unrelated", "paved_road": "split"}]


def test_closed_vocabulary_and_legacy_frontmatter():
    assert DECLINE_REASON_CODES == ("already-covered", "not-worth-churn", "too-speculative", "stale", "out-of-scope")
    legacy = "---\nid: old\nkind: declined\nlink: box-1\nreopen_after_days: 7\n---\nReason"
    record, body = parse_record(legacy)
    # A default code or an explicit YAML null would rewrite historical records.
    assert (record.reason_code, render_record(record, body)) == (None, legacy)
    coded = DecisionRecord(**record.model_dump(exclude_none=True), reason_code="too-speculative")
    assert parse_record(render_record(coded, body)) == (coded, body)
    with pytest.raises(ValidationError):
        DecisionRecord(**record.model_dump(exclude_none=True), reason_code="other")


@pytest.mark.parametrize("kind", ["declined", "tombstone", "author"])
def test_triage_requires_codes_only_for_negative_replies(kind):
    stored = dict(verdict=kind, produced_by_spec_version="1.0", rationale="why")
    fields = dict(verdict=kind, summary="what", rationale="why", evidence=[], link="old" if kind == "tombstone" else None, reopen_after_days=None if kind == "author" else 4)
    if kind == "author":
        with pytest.raises(ValidationError):
            Verdict(**stored, reason_code="stale")
        with pytest.raises(ValidationError):
            triage.TriageReply(**fields, reason_code="stale")
    else:
        # Historical verdicts may omit the code, fresh replies cannot.
        assert (Verdict(**stored).reason_code, Verdict(**stored, reason_code="stale").reason_code) == (None, "stale")
        with pytest.raises(ValidationError):
            Verdict(**stored, reason_code="other")
        with pytest.raises(ValidationError):
            triage.TriageReply(**fields)
        with pytest.raises(ValidationError):
            triage.TriageReply(**fields, reason_code="other")


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["declined", "tombstone"])
async def test_record_keeps_the_reply_code(kind, monkeypatch):
    link = "existing" if kind == "tombstone" else None
    result = triage.TriageReply.model_validate_json(triage_reply(kind, link=link))
    commit = AsyncMock()
    monkeypatch.setattr(triage, "commit_record", commit)
    await triage._record(Mock(), Mock(), Mock(), "box-7", kind, link or "box-7", result, "request")
    record, _ = parse_record(commit.await_args.args[-1].decode())
    # A single fallback would mislabel one of these two decisions.
    assert record.reason_code == ("already-covered" if kind == "tombstone" else "not-worth-churn")


@pytest.mark.asyncio
async def test_dismiss_and_superseded_record_distinct_reasons(tmp_path, monkeypatch):
    message = Message.model_construct(id="box-7", seq=7, summary="request", resolution=None, verdict=Verdict(verdict="author", produced_by_spec_version="0.1", rationale="old"))
    checkout = Mock(repo=tmp_path)
    box = Mock()
    box.get.return_value = message
    box.pending.return_value = [message]
    monkeypatch.setattr(triage, "validate_ids", lambda *args: box)
    monkeypatch.setattr(triage.Driver, "from_config", Mock())
    monkeypatch.setattr(triage, "recover_retro_ticket", AsyncMock(return_value=None))
    commit = AsyncMock()
    monkeypatch.setattr(triage, "commit_record", commit)
    await triage.dismiss(checkout, [message.id])
    await triage._settle_pass(checkout, Mock(), box, SPEC, [], 1, [])
    assert [parse_record(c.args[-1].decode())[0].reason_code for c in commit.await_args_list] == ["not-worth-churn", "stale"]


@pytest.mark.asyncio
async def test_reopen_clears_tombstone_code_before_author(tmp_path, monkeypatch):
    message = Message.model_construct(id="box-7", seq=7, summary="request", message_class="suggestion", origin="test", stage=None, outcome=None, reopen=True, verdict=None)
    checkout = SimpleNamespace(repo=tmp_path, config=SimpleNamespace(routing_default_tier="medium", routing=[]))
    box = Mock()
    box.pending.return_value = [message]
    reply = triage.TriageReply(verdict="tombstone", link="prior", summary="seen", rationale="old", evidence=[], reopen_after_days=7, reason_code="already-covered")
    driver = Mock(run=AsyncMock(return_value=SimpleNamespace(outcome="ok", artifact=reply)))
    monkeypatch.setattr(triage, "recover_retro_ticket", AsyncMock(return_value=None))
    monkeypatch.setattr(triage, "neighbors_block", AsyncMock(return_value="none"))
    monkeypatch.setattr(triage, "list_open_tickets", AsyncMock(return_value="none"))
    monkeypatch.setattr(triage, "author", AsyncMock(return_value=SimpleNamespace(stem="new")))
    # model_copy skips validation, so check the converted reply before Verdict drops fields.
    copy = triage.TriageReply.model_copy

    def validated_copy(self, **kwargs):
        return triage.TriageReply.model_validate(copy(self, **kwargs).model_dump())

    monkeypatch.setattr(triage.TriageReply, "model_copy", validated_copy)
    await triage._settle_pass(checkout, driver, box, SPEC, [], 1, [])
    assert box.record_verdict.call_args.args[1].verdict == "author"


@pytest.mark.parametrize("model", [requisition.RequisitionReply, RequisitionResult])
def test_review_codes_follow_verdict(model):
    args = dict(summary="review", findings=FINDINGS)
    with pytest.raises(ValidationError):
        model(**args, verdict="rma")
    with pytest.raises(ValidationError):
        model(**args, verdict="rma", reason_code="other")
    with pytest.raises(ValidationError):
        model(verdict="approve", summary="ok", findings=[], reason_code="stale")
    assert [model(**args, verdict="snag", reason_code=c).reason_code for c in ("stale", None)] == ["stale", None]


@pytest.mark.asyncio
async def test_review_ticket_distinguishes_provider_and_mechanical_snag(tmp_path, monkeypatch):
    inputs = ("ticket", "context", "prior_review")
    spec = '---\nllm_surface: requisition_review\ntier: high\neffort: high\nversion: "3.30"\n---\n## Role\n## Task\n## Inputs\n'
    spec += "".join(f"<<clutch-data:begin {key}>>\n{{{{{key}}}}}\n<<clutch-data:end {key}>>\n" for key in inputs)
    (tmp_path / "requisition_review.md").write_text(spec + "## Output format\nreason_code\n## On-failure\n")
    monkeypatch.setattr(requisition, "review_target", Mock())
    monkeypatch.setattr(requisition, "_base_render", Mock(return_value="base"))
    monkeypatch.setattr(requisition, "implement_inputs", Mock(return_value={"context": "here"}))
    driver = Mock()
    driver.race = AsyncMock()
    outcomes = []
    for text in (requisition_reply("rma", FINDINGS, reason_code="too-speculative"), "invalid"):
        driver.race.return_value = dict(text=text, input_tokens=1, output_tokens=2, provider="fake", model="test", usd=0)
        result = await requisition.review_ticket(
            driver,
            repo=tmp_path,
            stem="one",
            text="draft",
            specs_dir=tmp_path,
            coverage_map=None,
            tier="high",
            stem_slot="one",
            run_seq=1,
            attempt=1,
            call_seq=1,
            expected_budget="surface",
            prior="none",
        )
        outcomes.append((result.verdict, result.mechanical, result.reason_code))
    assert outcomes == [("rma", None, "too-speculative"), ("snag", "invalid reply", None)]


@pytest.fixture
def db(tmp_path):
    with StateDB(tmp_path / "state.duckdb", clock=lambda: datetime(2026, 1, 1, tzinfo=UTC)) as db:
        yield db


def test_box_mutations_and_validation(db, tmp_path):
    pid = db.register_project(slug="demo", root_path=tmp_path)["id"]
    add = dict(project_id=pid, box_id="mine", message_class="suggestion", summary="review")
    resolve = dict(box_id="mine", state="declined", link="decision", rationale="old", reason_code="stale")
    # Missing reads return None while resolution must distinguish an unknown ID.
    assert db.get_suggestion_box_item(box_id="mine") is None
    with pytest.raises(UnknownBoxItemError):
        db.resolve_suggestion_box_item(**resolve)
    with pytest.raises(UnknownProjectError):
        db.add_suggestion_box_item(**(add | dict(project_id="missing")))
    for bad in (dict(box_id=" "), dict(summary=" "), dict(message_class="other"), dict(payload=[])):
        with pytest.raises(ValueError):
            db.add_suggestion_box_item(**(add | bad))
    item = db.add_suggestion_box_item(**add, payload={"source": 7}, request_id="add")
    ts = "2026-01-01T00:00:00+00:00"
    # Reject generated IDs, undecoded JSON and changed initial timestamps.
    assert item == dict(**add, payload={"source": 7}, payload_json='{"source": 7}', state="pending", created_at=ts, updated_at=ts)
    with pytest.raises(DuplicateRowError):
        db.add_suggestion_box_item(**add)
    with pytest.raises(ValueError):
        db.list_suggestion_box(state="other")
    for bad in (
        dict(state="pending"),
        dict(state="ticket"),
        dict(link=" "),
        dict(rationale=" "),
        *(dict(state=s, reason_code=c) for s in ("declined", "tombstone") for c in (None, "other")),
    ):
        with pytest.raises(ValueError):
            db.resolve_suggestion_box_item(**(resolve | bad))
    db.clock = lambda: datetime(2026, 1, 2, tzinfo=UTC)
    updated = db.resolve_suggestion_box_item(**resolve, request_id="finish")
    payload = {"source": 7, "resolution": dict(kind="declined", link="decision", rationale="old", reason_code="stale")}
    # Replacing the payload would drop source, and a stale timestamp would match creation.
    assert updated == dict(item, state="declined", payload=payload, payload_json=json.dumps(payload), updated_at="2026-01-02T00:00:00+00:00")
    # Replaying a request must bypass the pending check and avoid a second event.
    assert db.resolve_suggestion_box_item(**resolve, request_id="finish") == updated
    assert [(e["event_type"], json.loads(e["payload_json"])) for e in db.list_events(project_id=pid)[1:]] == [("box.add", item), ("box.resolve", updated)]
    with pytest.raises(ValueError):
        db.resolve_suggestion_box_item(**resolve)
    db.add_suggestion_box_item(**dict(add, box_id="accepted"))
    accepted = db.resolve_suggestion_box_item(box_id="accepted", state="ticket", link="new", rationale="needed")
    # A ticket resolution still includes an explicit null in the otherwise empty payload.
    assert accepted["payload"] == {"resolution": dict(kind="ticket", link="new", rationale="needed", reason_code=None)}


@pytest.mark.asyncio
async def test_author_and_review_rma_reason_code_counted(db, tmp_path):
    rig = Rig(db, tmp_path)
    rig.verdict = "rma"
    ticket = await author_and_review(**rig.args, review_fn=rig.req)
    tid = ticket["ticket_id"]
    assert db.get_ticket_revision(ticket_id=tid)["spec"]["requisition"]["reason_code"] == "out-of-scope"
    args = dict(project_id=rig.pid, ticket_id=tid, expected_rev=1)
    for action, code in (("confirm", "stale"), ("reject", "other")):
        with pytest.raises(ValueError):
            db.apply_verdict(**args, action=action, reason_code=code)
    response = db.apply_verdict(**args, action="reject", reason_code="too-speculative")
    assert (response["reason_code"], json.loads(db.list_events()[-1]["payload_json"])) == ("too-speculative", response)
    other = db.register_project(slug="other", root_path=tmp_path / "other")["id"]
    # Count earlier revisions too, excluding coded snags and uncoded legacy RMAs.
    for pid, status, code in [(other, "rma", "stale"), (rig.pid, "snag", "stale"), (rig.pid, "rma", None), (rig.pid, "rma", "other")]:
        db.upsert_ticket(
            project_id=pid,
            stem="middle",
            source_kind="manual",
            kind="feature",
            priority="P1",
            base_sha="base",
            fence=[],
            boundary={},
            review_status=status,
            spec={"requisition": {"reason_code": code}},
        )
    for key, pid, state, code in [("z", rig.pid, "declined", "out-of-scope"), ("b", other, "declined", "stale"), ("a", rig.pid, "tombstone", "already-covered")]:
        db.add_suggestion_box_item(box_id=key, project_id=pid, message_class="bug_report", summary="issue")
        db.resolve_suggestion_box_item(box_id=key, state=state, link="target", rationale="why", reason_code=code)
    db.clock = lambda: datetime(2026, 1, 2, tzinfo=UTC)
    db.add_suggestion_box_item(box_id="0", project_id=rig.pid, message_class="suggestion", summary="late", payload={"resolution": {"reason_code": "stale"}})
    # Insertion order breaks the tie, and ID-only order puts the late item first.
    assert [row["box_id"] for row in db.list_suggestion_box()] == ["a", "b", "z", "0"]
    # b matches only the state, a matches only the project.
    assert db.list_suggestion_box(project_id=rig.pid, state="declined") == [db.get_suggestion_box_item(box_id="z")]
    # UNION would collapse the shared out-of-scope code. Only the other project contributes stale.
    assert list(db.decline_reason_counts(project_id=rig.pid).items()) == list(zip(DECLINE_REASON_CODES, [1, 0, 0, 0, 2]))
    assert list(db.decline_reason_counts().items()) == list(zip(DECLINE_REASON_CODES, [1, 0, 0, 2, 2]))
