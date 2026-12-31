"""Reproduce Author exceeding the render bound on a large ticket history."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Regression script that checks whether the Author prompt stays within RENDER_BOUND_CHARS when the repo tracks 10,000 ticket-history files, and prints a JSON pass/defect/error result.
# relates: [clutch/author.py, clutch/box.py, clutch/runner.py, clutch/specs/__init__.py]
# owner: engine
# verified: dc40a42d
# hash: cf2c712c68ec9dee15626ff599e396be23a1930105cdac6fc378f73ff40368a7

import asyncio
import json
import sys
import traceback
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch


class Rendered(Exception):
    """Stop the fake driver before review or publication."""


def reproduce() -> str:
    from clutch import author
    from clutch.box import Message
    from clutch.runner import SPECS_DIR
    from clutch.specs import RENDER_BOUND_CHARS, RenderOverBound, load_spec

    spec = load_spec((SPECS_DIR / "author.md").read_text())
    tracked = ["README.md", "clutch/author.py", "tickets_helper.py"]
    tracked.extend(f"tickets/merged-history-{i:06}/evidence/engine-log.jsonl" for i in range(10_000))
    checkout = SimpleNamespace(
        repo=Path("/repo"),
        git=SimpleNamespace(ls_files=AsyncMock(return_value=tracked)),
        journal=Mock(read=lambda: []),
        config=SimpleNamespace(routing_default_tier="medium"),
        env={},
    )
    message = Message.model_construct(id="box-001237", seq=1237, message_class="suggestion", summary="new concern", bug_origin=None, has_repro=None, verdict=SimpleNamespace(rationale="observed"))

    async def run(stage, *args, **kwargs):
        rendered = stage.render(None, [])
        if not isinstance(rendered, str) or not 0 < len(rendered) <= RENDER_BOUND_CHARS:
            raise RuntimeError("expected a nonempty Author prompt within the render bound")
        raise Rendered

    with patch.multiple(
        author,
        load_spec=lambda text: spec,
        list_open_tickets=AsyncMock(return_value="none"),
        neighbors_block=AsyncMock(return_value="none"),
        context_block=lambda *args: "none",
    ):
        try:
            asyncio.run(author.author(checkout, SimpleNamespace(run=run), SimpleNamespace(), message, 1))
        except RenderOverBound:
            return "defect"
        except Rendered:
            return "pass"
    raise RuntimeError("Author returned before rendering")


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
