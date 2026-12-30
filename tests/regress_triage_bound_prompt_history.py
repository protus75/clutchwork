"""Reproduce triage exceeding the render bound on a long-lived checkout."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Standalone regression script that checks whether triage's prompt goes over the render bound when the merge history and decision registry are long, and reports pass, defect or error as JSON.
# relates: [clutch/box.py, clutch/journal.py, clutch/runner.py, clutch/specs/__init__.py, clutch/triage.py]
# owner: engine
# verified: 4c414d36
# hash: d829f596ca3fc1ba3f36b4f11f4d746777dbe32309d61f069eed6590bb3055c6

import asyncio
import json
import sys
import traceback
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch


def reproduce() -> str:
    from clutch import triage
    from clutch.box import DecisionRecord, Message
    from clutch.journal import EventType
    from clutch.runner import SPECS_DIR
    from clutch.specs import RENDER_BOUND_CHARS, RenderOverBound, load_spec

    spec = load_spec((SPECS_DIR / "triage.md").read_text())
    history = [SimpleNamespace(type=EventType.STATE_TRANSITION, ticket=f"merged-ticket-history-{i}", body={"to": "merged"}) for i in range(1500)]
    registry = [(DecisionRecord(id=f"declined-box-{i:06}", kind="declined", link=f"box-{i:06}", reopen_after_days=30), "summary " * 38) for i in range(1, 1501)]
    message = Message.model_construct(id="box-001501", seq=1501, message_class="suggestion", summary="new concern", origin="test", stage=None, outcome=None, verdict=None)
    checkout = SimpleNamespace(repo=Path("/repo"), config=SimpleNamespace(routing_default_tier="medium", routing=[]))
    box = SimpleNamespace(pending=lambda: [message])
    rendered = None

    async def run(stage, *args, **kwargs):
        nonlocal rendered
        rendered = stage.render(None, [])
        return SimpleNamespace(outcome="failed")

    with patch.multiple(
        triage, read_registry=lambda repo: registry, recover_retro_ticket=AsyncMock(return_value=None), list_open_tickets=AsyncMock(return_value=""), neighbors_block=AsyncMock(return_value="")
    ):
        try:
            asyncio.run(triage._settle_pass(checkout, SimpleNamespace(run=run), box, spec, history, 0, frozenset()))
        except RenderOverBound:
            return "defect"
    if not isinstance(rendered, str) or not 0 < len(rendered) <= RENDER_BOUND_CHARS:
        raise RuntimeError("expected a nonempty triage prompt within the render bound")
    return "pass"


def main() -> int:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    try:
        result = reproduce()
    except Exception:
        traceback.print_exc(file=sys.stderr)
        print(json.dumps({"regression_result": "error"}))
        return 2
    print(json.dumps({"regression_result": result}))
    return 0 if result == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
