"""Prompt history is bounded independently of triage's resolution evidence."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Unit tests that triage's merged and decisions prompt blocks each stay within their own budget, keep the newest entries with an omitted-count marker, and still check omitted old links and records during resolution.
# relates: [clutch/box.py, clutch/journal.py, clutch/specs/__init__.py, clutch/triage.py]
# owner: engine
# verified: 82b501a7
# hash: 0a3cc75083b7ed0e795606b8269bf81aa43af203417e6b198e4594cb0b6ddbfb

from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from clutch import triage
from clutch.box import DecisionRecord, Message, Resolution, record_path
from clutch.journal import EventType
from clutch.specs import RENDER_BOUND_CHARS, load_spec

SPEC = load_spec(
    """---
llm_surface: triage
tier: medium
effort: medium
version: "1.1"
---
## Role
## Task
## Inputs
"""
    + "".join(f"<<clutch-data:begin {name}>>\n{{{{{name}}}}}\n<<clutch-data:end {name}>>\n" for name in ("message", "open_tickets", "merged", "decisions", "neighbors", "retry_findings"))
    + "## Output format\n## On-failure\n"
)


def transition(stem, state="merged"):
    return SimpleNamespace(ticket=stem, type=EventType.STATE_TRANSITION, body={"to": state})


def decision(seq):
    kind = "declined" if seq % 2 else "tombstone"
    return DecisionRecord(id=f"{kind}-box-{seq}", kind=kind, link="target", reopen_after_days=30)


@pytest.fixture
def settle(tmp_path, monkeypatch):
    checkout = SimpleNamespace(repo=tmp_path, config=SimpleNamespace(routing_default_tier="medium", routing=[]))
    monkeypatch.setattr(triage, "recover_retro_ticket", AsyncMock(return_value=None))
    monkeypatch.setattr(triage, "neighbors_block", AsyncMock(return_value="none"))
    monkeypatch.setattr(triage, "list_open_tickets", AsyncMock(return_value="none"))
    monkeypatch.setattr(triage, "committed", AsyncMock(side_effect=lambda checkout, path: path == record_path("declined-box-1")))
    monkeypatch.setattr(triage, "commit_record", AsyncMock())

    async def settle_message(history, registry, link=None, seq=2001):
        monkeypatch.setattr(triage, "read_registry", lambda repo: registry)
        message = Message.model_construct(id=f"box-{seq}", seq=seq, message_class="suggestion", summary="concern", origin="test", stage=None, outcome=None, verdict=None)
        box = SimpleNamespace(pending=lambda: [message], messages=lambda: [], resolve=Mock())
        result = SimpleNamespace(prompt=None, resolve=box.resolve)

        async def run(stage, *args, **kwargs):
            result.prompt = stage.render(None, [])
            if link is None:
                return SimpleNamespace(outcome="failed")
            reply = triage.TriageReply(verdict="tombstone", reason_code="already-covered", link=link, summary="duplicate", rationale="seen", evidence=[], reopen_after_days=30)
            return SimpleNamespace(outcome="ok", artifact=reply)

        result.run = AsyncMock(side_effect=run)
        await triage._settle_pass(checkout, result, box, SPEC, history, 0, frozenset())
        return result

    return settle_message


def block(prompt, name):
    return prompt.split(f"<<clutch-data:begin {name}>>\n")[1].split(f"\n<<clutch-data:end {name}>>")[0]


@pytest.mark.asyncio
async def test_short_history(settle):
    empty = await settle([], [])
    # Wrong: inserting markers even for empty blocks.
    assert (block(empty.prompt, "merged"), block(empty.prompt, "decisions")) == ("", "")
    legacy = decision(1).model_copy(update={"id": "legacy"})
    small = await settle([transition("alpha"), transition("beta"), transition("open", "running")], [(decision(2), "first\nsecond"), (legacy, "")])
    # Wrong: truncating short inputs, including unmerged tickets or emitting entire bodies.
    assert block(small.prompt, "merged") == "alpha\nbeta"
    assert block(small.prompt, "decisions") == "legacy: declined, link=target, \ntombstone-box-2: tombstone, link=target, first"


@pytest.fixture
def long_history():
    # Each line including newline costs 25 or 300 characters. Each marker displaces one line (two for merged).
    stems = [f"merged-{i:017}" for i in range(2000, 0, -1)]
    history = [transition(stems[-1], "running"), *map(transition, stems)]
    records = [decision(i) for i in range(1, 2001)]
    registry = []
    decisions = []
    for record in records:
        prefix = f"{record.id}: {record.kind}, link=target, "
        summary = "x" * (299 - len(prefix))
        registry.append((record, summary))
        decisions.append(prefix + summary)
    registry.sort(key=lambda item: item[0].id)
    return history, registry, stems, decisions


@pytest.mark.asyncio
@pytest.mark.parametrize("target", ["merged", "decisions"])
async def test_recent_prompt_preserves_old_links(settle, long_history, target):
    history, registry, stems, decisions = long_history
    result = await settle(history, registry, stems[0] if target == "merged" else "declined-box-1")
    merged = block(result.prompt, "merged")
    records = block(result.prompt, "decisions")
    # Wrong: unbounded render or spending the other block's budget.
    assert len(result.prompt) <= RENDER_BOUND_CHARS
    assert len(merged) <= triage.MERGED_PROMPT_BUDGET_CHARS
    assert len(records) <= triage.DECISIONS_PROMPT_BUDGET_CHARS
    # Wrong: lexical order, first transition, missing marker or dropping an extra line.
    assert merged.splitlines() == ["... (402 older merged stems omitted)", *stems[402:]]
    assert records.splitlines() == ["... (1601 older decisions omitted)", *decisions[1601:]]
    # Wrong: validating the omitted target against only the displayed suffix.
    result.resolve.assert_called_once_with("box-2001", Resolution(kind="tombstone", link="tombstone-box-2001"))


@pytest.mark.asyncio
async def test_omitted_existing_record(settle, long_history):
    history, registry, *_ = long_history
    result = await settle(history, registry, seq=1)
    # Wrong: reprocessing an omitted decision or skipping its resolution.
    result.run.assert_not_called()
    result.resolve.assert_called_once_with("box-1", Resolution(kind="declined", link="declined-box-1"))


def test_oversized_newest():
    # Wrong: retaining an oversized entry, skipping it for an older one, or overflowing a tiny budget.
    lines = ["old", "x" * 100]
    assert triage._bound_prompt_lines(lines, 40, "decisions") == "... (2 older decisions omitted)"
    assert len(triage._bound_prompt_lines(lines, 5, "decisions")) <= 5
