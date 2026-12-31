# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Checks that the plan-ticket-drain and plan-ticket-serve prompts rendered by clutch/ask.py include the same session-handoff, events-monitor, and once-per-release roadmap-gate rules.
# relates: [clutch/ask.py]
# owner: clutch/ask.py
# verified: ef7bdc3c
# hash: e5fcef44ee7eba2f7ed7466fa6e7556ccf9dd947e9028f90db0b4d83b530c99e
from pathlib import Path
from types import SimpleNamespace

import pytest

from clutch import ask


def render(kind):
    repo = Path("/repo")
    config = SimpleNamespace(state_dir=repo / ".clutch", ask_notes=None)
    return ask.render(kind, "", config, repo)


@pytest.mark.parametrize("kind", ["plan-ticket-drain", "plan-ticket-serve"])
def test_session_handoff(kind):
    text = render(kind)
    for phrase in (
        "20 merged tickets",
        "write a HANDOFF section at the end of the log, report, and stop",
        "End the handoff report",
    ):
        assert phrase not in text, phrase

    supervising = text.index("Supervising:")
    tick = text.index("- Priority is the order:", supervising)
    log = text.index("- Keep a log the next tick reads", tick)
    closing = text.index("Closing each phase:", log)
    handoff = text[log:closing]
    for phrase in (
        "Keep a log the next tick reads, recording every action, verdict, and filing.",
        "Before the before-start checks finish, read the HANDOFF section at the end of the log if present, then read the live queue",
        "There is no merged-ticket count cap. Run continuously until the stop condition holds or the owner stops the session.",
        "The HANDOFF section holds only decisions made and why, open threads, verdicts about to be executed, and instructions the owner gave in chat that no ticket holds",
        "never copies ticket stems, statuses, order, or engine state",
        "The next session reads those from `clutch view snapshot` and `clutch view status`",
        "End each reply with a Still open: list.",
    ):
        assert phrase in handoff, phrase

    monitor = text[tick:log]
    for phrase in (
        "Arm `clutch view events` under your agent's monitor facility once with the longest timeout the facility allows",
        "re-arm only when it expires",
        "never write a loop that polls `clutch view status`, `clutch prompt drafts`, or a process list on a timer",
    ):
        assert phrase in monitor, phrase

    closure = text[closing:].splitlines()[1]
    for phrase in (
        "with nothing running or confirmed unrun",
        "all rows of the current phase merged",
        "one phase-release ticket per project",
        "avoid repeating a release",
    ):
        assert phrase in closure, phrase


def test_shared_session_rules_match():
    drain = render("plan-ticket-drain")
    serve = render("plan-ticket-serve")

    def rules(text):
        log = next(line for line in text.splitlines() if line.startswith("- Keep a log the next tick reads"))
        closure = next(line for line in text.splitlines() if line.startswith("- Once the queue has drained"))
        monitor = text.split("Arm `clutch view events`", 1)[1].split(" Start new authoring", 1)[0]
        return log, closure, monitor

    assert rules(drain) == rules(serve)


@pytest.mark.parametrize("kind", ["plan-ticket-drain", "plan-ticket-serve"])
def test_kickoff_verb_has_no_merge_cap(kind):
    guide = Path(__file__).resolve().parents[2] / "docs/how-clutch-works.md"
    rows = [line for line in guide.read_text().splitlines() if line.startswith(f"| `prompt {kind}` |")]
    assert rows, kind
    for row in rows:
        assert "20 merged tickets" not in row
