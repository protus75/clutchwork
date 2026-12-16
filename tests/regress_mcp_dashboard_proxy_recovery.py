"""Run the carried dashboard regression against the current checkout."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Builds the UI dashboard bundle and runs the node MCP dashboard proxy-recovery regression script against it, reporting pass/defect/error as JSON
# relates: [dev.py]
# owner: dev.py
# verified: 895b22f6
# hash: 753c096c82a0392d5c37d37a182ff896018f178ce01e474baaaafd8de48e74a8

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    import dev

    try:
        out = dev.build_ui_bundle(root=ROOT, out=ROOT / ".clutch/scratch/mcp-dashboard-proxy-regression.html")
        result = subprocess.run(
            ["node", str(ROOT / "tests/mcp_app_dashboard_proxy_recovery.js"), str(out)],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
        print(error, file=sys.stderr)
        print(json.dumps({"regression_result": "error"}))
        return 2
    if result.returncode:
        print(result.stderr, file=sys.stderr)
    print(json.dumps({"regression_result": "defect" if result.returncode else "pass"}))
    return 1 if result.returncode else 0


if __name__ == "__main__":
    sys.exit(main())
