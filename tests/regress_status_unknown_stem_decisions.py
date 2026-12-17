"""Detect unknown-stem decisions permanently pinned in status."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Standalone regression probe that reports pass, defect or error, depending on whether status projection still keeps unknown-stem control decisions as permanent verdict rows
# relates: [clutch/journal.py, clutch/status.py]
# owner: engine
# verified: 90e36475
# hash: 16d2d1ecf903f78517ee1c727d79c0659ece1795fccd519c85f100032c776fc9

import json
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    try:
        from clutch.journal import EventType
        from clutch.status import project

        def decision(reason):
            return SimpleNamespace(
                type=EventType.SIGNAL,
                ticket=None,
                key=None,
                ts="2026-01-01T00:00:00+00:00",
                body={"kind": "control_decision", "request_id": "request", "verb": "confirm", "stem": "foreign-stem", "decision": "stale", "reason": reason},
            )

        unknown = project([decision("name a journaled stem or an existing ticket.md")]).verdict_decisions
        other = project([decision("hold changed")]).verdict_decisions
        passed = unknown == () and other == (("request", "confirm", "foreign-stem", "stale", "hold changed"),)
    except Exception as exc:
        print(f"regression prerequisite error: {exc}", file=sys.stderr)
        print(json.dumps({"regression_result": "error"}))
        return 2
    print(json.dumps({"regression_result": "pass" if passed else "defect"}))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
