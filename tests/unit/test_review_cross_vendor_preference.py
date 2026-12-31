"""Review routing, recorded vendor facts and their projections."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Unit tests for cross-vendor review routing: vendor preference partitioning, review_vendor classification and signals, workspace route selection, handoff payloads, and the projections of vendor counts and the scorecard.
# relates: [clutch/config.py, clutch/effects.py, clutch/journal.py, clutch/llm.py, clutch/llmeffect.py, clutch/pipeline.py, clutch/providers.py]
# owner: engine
# verified: ca265ccf
# hash: dce88327d1f8dfca1fa7ca8a9a2b9fbed0ab0c8f2d9078660c9027a62ea95b0c

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError

from clutch.config import Panel
from clutch.effects import Effects
from clutch.journal import EventType
from clutch.llm import LLMRequest, LLMResult
from clutch.llmeffect import llm_call
from clutch.pipeline import ReviewResult
from clutch.providers import ProviderLLM, ProviderSession, ReviewVendorFact, classify_review_vendor, last_implement_provider, panel_members, prefer_cross_vendor
from clutch.redact import Redactor
from clutch.retro import project_window
from clutch.scorecard import ReviewVendorRow, panel_lines, project_scorecard
from clutch.statedb import StateDB
from clutch.timers import Timers
from clutch.workspace import ReviewRouteSelection, WorkspaceError, load_workspace, select_review_provider
from tests.fakes import FakeClock, FakeFileSystem, FakeJournal
from tests.unit.test_evidence_envelope import config
from tests.unit.test_fileless_pipeline import Rig
from tests.unit.test_panel_scorecard import worked


def test_stable_partition():
    route = ["a1", "c1", "a2", "b1"]
    assert prefer_cross_vendor(route, "a", provider_of=lambda name: name[0]) == ("c1", "b1", "a1", "a2")
    assert prefer_cross_vendor(route, None, provider_of=lambda name: name[0]) == tuple(route)


def test_classify_review_vendor_distinct():
    assert classify_review_vendor(("a", "b"), "b", "a", provider_of=str) == ReviewVendorFact("distinct", None, "a", "b")


def test_classify_review_vendor_same_held():
    assert classify_review_vendor(("a", "b"), "a", "a", provider_of=str) == ReviewVendorFact("same", "held", "a", "a")


def test_classify_review_vendor_same_none_routed():
    assert classify_review_vendor(("a",), "a", "a", provider_of=str) == ReviewVendorFact("same", "none_routed", "a", "a")


def test_latest_ticket_implementation():
    journal = FakeJournal()
    for ticket, key, provider in [
        ("t", "llm/t/1/implement/0/1", "old"),
        ("t", "llm/t/2/implement/0/1", "latest"),
        ("other", "llm/other/2/implement/0/1", "foreign"),
        ("t", "llm/t/2/review/0/2", "review"),
        ("t", "llm/t/2/implement/0/bad", "malformed"),
    ]:
        journal.append(EventType.EFFECT_COMPLETION, {"result": {"provider": provider}}, ticket=ticket, key=key)
    assert last_implement_provider(journal.read(), "t") == "latest"


def test_panel_members(tmp_path):
    cfg = config(tmp_path)
    cfg.routing[0].panel = Panel(size=2, combine="findings-union")
    cfg.routing[0].candidates.append(cfg.routing[0].candidates[1].model_copy(update={"model": "third"}))
    assert [s.model for s in panel_members(cfg, "medium", "review", implement_provider="claude")] == ["requested-codex", "third"]


@pytest.fixture
def client(tmp_path):
    cfg = config(tmp_path)
    journal = FakeJournal()
    seams = dict(journal=journal, clock=journal.clock, sleep=AsyncMock(side_effect=AssertionError("unexpected wait")))
    session = ProviderSession(cfg, timers=Timers(**seams), **seams)
    llm = ProviderLLM(cfg, exec_=None, fs=FakeFileSystem(), env={}, cwd=tmp_path, timeout=1, session=session)

    async def invoke(req, served, **kwargs):
        return LLMResult("reply", 1, 2, served.provider.name, served.model, 0.1)

    llm._invoke = invoke
    return llm, journal


async def call(client, surface="review", seq=2):
    llm, journal = client
    req = LLMRequest(surface, "prompt", "medium", "low", "t", None)
    result = await llm_call(Effects(journal), llm, req, Redactor({}), ticket="t", stem="t", run_seq=seq, attempt=0, call_seq=1)
    signals = [(e.ticket, e.key, e.body) for e in journal.read() if e.type == EventType.SIGNAL and e.body.get("signal") == "review_vendor"]
    return result["provider"], signals


def implemented(journal):
    journal.append(EventType.EFFECT_COMPLETION, {"cost": {"provider": "claude"}, "result": {"provider": "codex"}}, ticket="t", key="llm/t/1/implement/0/1")


@pytest.mark.asyncio
@pytest.mark.parametrize("hold", ["quota", "auth", "breaker", "unrouted", "available", "panel"])
async def test_admitted_call(client, hold):
    llm, journal = client
    implemented(journal)
    cfg = llm._config
    if hold == "quota":
        llm.session.quota(cfg.providers[1])
    elif hold == "auth":
        llm.session.auth_excluded.add("codex")
    elif hold == "breaker":
        for i in range(cfg.circuit_breaker.k):
            llm.session.thresh.record_outcome("codex", "outage", ticket="t", call_key=str(i))
    elif hold == "unrouted":
        cfg.routing[0].candidates.pop()
    elif hold == "panel":
        cfg.routing[0].panel = Panel(size=2, combine="findings-union")
    seq = "m0-2" if hold == "panel" else 2
    distinct = hold in ("available", "panel")
    provider = "codex" if distinct else "claude"
    reason = None if distinct else "none_routed" if hold == "unrouted" else "held"
    body = dict(signal="review_vendor", outcome="distinct" if distinct else "same", reason=reason, implement_provider="claude", review_provider=provider, call_key=f"llm/t/{seq}/review/0/1")
    assert await call(client, seq=seq) == (provider, [("t", None, body)])


@pytest.mark.asyncio
@pytest.mark.parametrize("surface", ["review", "implement", "diagnose", "triage", "author", "requisition_review"])
async def test_unchanged_without_review_context(client, surface):
    if surface != "review":
        implemented(client[1])
    assert await call(client, surface) == ("claude", [])


@pytest.mark.asyncio
async def test_admitted_call_replay_emits_no_duplicate_review_vendor(client):
    implemented(client[1])
    await call(client)
    provider, signals = await call(client)
    assert (provider, len(signals)) == ("codex", 1)


@pytest.mark.asyncio
async def test_admitted_call_session_without_journal(client):
    llm, journal = client
    implemented(journal)
    session = llm.session
    llm.session = SimpleNamespace(thresh=session.thresh, clock=session.clock, unavailable=session.unavailable)
    assert await call(client) == ("claude", [])


@pytest.mark.parametrize("route", ["' ': a", "review: ' '", "review: []", "review: [a, ' ']"])
def test_invalid_workspace_route(tmp_path, route):
    (tmp_path / "workspace.yaml").write_text(f"provider_routes: {{{route}}}")
    with pytest.raises(WorkspaceError):
        load_workspace(tmp_path)


@pytest.mark.parametrize(
    ("route", "held", "selection"),
    [
        ("a", (), ReviewRouteSelection("a", ("a",), ReviewVendorFact("same", "none_routed", "a", "a"))),
        ("[a, b, c]", ("b",), ReviewRouteSelection("c", ("b", "c", "a"), ReviewVendorFact("distinct", None, "a", "c"))),
        ("[a, b]", ("b",), ReviewRouteSelection("a", ("b", "a"), ReviewVendorFact("same", "held", "a", "a"))),
        ("[a, b]", ("a", "b"), ReviewRouteSelection(None, ("b", "a"), None)),
    ],
)
def test_workspace_selection(tmp_path, route, held, selection):
    (tmp_path / "workspace.yaml").write_text(f"provider_routes: {{review: {route}}}")
    assert select_review_provider(load_workspace(tmp_path), implement_provider="a", unavailable=held) == selection


@pytest.mark.parametrize(("vendor", "reason"), [("distinct", "held"), ("same", None), ("same", "invalid"), (None, "none_routed")])
def test_invalid_pair(vendor, reason):
    with pytest.raises(ValidationError):
        ReviewResult(verdict="approve", summary="ok", review_vendor=vendor, review_vendor_reason=reason)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("provider", "explicit", "expected"), [("a", {}, ("same", "held")), ("b", {}, ("distinct", None)), ("a", dict(review_vendor="same", review_vendor_reason="none_routed"), ("same", "none_routed"))]
)
async def test_fileless_handoff(tmp_path, provider, explicit, expected):
    with StateDB(tmp_path / "db", clock=FakeClock()) as db:
        rig = Rig(db, tmp_path)
        rig.worker = rig.worker.model_copy(update={"provider": "a", "model": "worker"})
        review = ReviewResult(verdict="approve", summary="ok", provider=provider, **explicit)
        result = await rig.run(code_review_fn=AsyncMock(return_value=review), review_candidates=("a", "b"))
        payload = db.list_stage_handoffs(ticket_id=result.ticket_id, stage="review")[0]["payload"]
        assert (payload["implement_provider"], payload["review_vendor"], payload["review_vendor_reason"]) == ("a", *expected)


PAIRS = [("same", "held"), ("distinct", None), ("same", "none_routed"), ("same", "held"), ("distinct", "held"), ("same", "other"), ("same", None)]


def test_project_counts(tmp_path):
    with StateDB(tmp_path / "db", clock=FakeClock()) as db:
        for slug, pairs in [("first", [("distinct", None)]), ("second", PAIRS)]:
            pid = db.register_project(slug=slug, root_path=tmp_path / slug)["id"]
            ticket = db.upsert_ticket(project_id=pid, stem="t", source_kind="manual", kind="feature", priority="P1", base_sha="base", spec={}, fence=[], boundary={})
            for attempt, payload in enumerate([{}, *(dict(review_vendor=v, review_vendor_reason=r) for v, r in pairs)], 1):
                db.record_handoff(ticket_id=ticket["ticket_id"], attempt_no=attempt, rev=1, worktree_path="tree", branch_sha="head", stage="review", status="approve", rung="default", payload=payload)
        assert db.review_vendor_counts() == dict(distinct=2, same=3, none_routed=1, held=2)
        assert db.review_vendor_counts(project_id=pid) == dict(distinct=1, same=3, none_routed=1, held=2)


@pytest.mark.parametrize("panel", [False, True])
def test_vendor_table(panel):
    journal = FakeJournal()
    for vendor, reason in PAIRS:
        journal.append(EventType.SIGNAL, dict(signal="review_vendor", outcome=vendor, reason=reason), ticket="t")
    events = worked() if panel else []
    card = project_scorecard(project_window(events + journal.read()))
    assert card.panel.vendors == (ReviewVendorRow("distinct", 1), ReviewVendorRow("same", 3, 1, 2))
    prefix = panel_lines(project_scorecard(project_window(events))) if panel else ["", "## Panel scorecard"]
    assert panel_lines(card) == prefix + ["", "| Review vendor | Reviews | None routed | Held |", "| --- | ---: | ---: | ---: |", "| distinct | 1 | 0 | 0 |", "| same | 3 | 1 | 2 |"]
