# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Builds the MCP app dashboard UI bundle and runs a node script checking its history controls against the step kinds in clutch.observe
# relates: [clutch/observe.py, dev.py]
# owner: engine
# verified: d49e4a7b
# hash: 6397b312fc45b908547fd9f45d9e1acfe0715221a886535b1e5113d05d3bbc21
import json
import subprocess
from pathlib import Path

import dev
from clutch.observe import STEP_KINDS

ROOT = Path(__file__).resolve().parents[2]


def test_dashboard_history(tmp_path):
    out = dev.build_ui_bundle(root=ROOT, out=tmp_path / "dashboard.html")
    subprocess.run(["node", str(ROOT / "tests/mcp_app_dashboard_history.js"), str(out), json.dumps(list(STEP_KINDS))], check=True, timeout=20)
