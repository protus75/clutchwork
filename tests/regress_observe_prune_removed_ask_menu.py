"""Detect menu commands that would fail snapshot's next-action lookup."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Regression script that reports a defect when any observe MENU entry names a command missing from clutch.help COMMANDS.
# relates: [clutch/help.py, clutch/observe.py]
# owner: engine
# verified: 7610a88a
# hash: d3b83b6373d9eb9e735ef5f6b493b72156d99c26ed1cbe8966ac3e407827d671

import json

from clutch.help import COMMANDS
from clutch.observe import MENU

if __name__ == "__main__":
    missing = {entry.command for entry in MENU.values()} - COMMANDS.keys()
    print(json.dumps({"regression_result": "defect" if missing else "pass"}))
    raise SystemExit(int(bool(missing)))
