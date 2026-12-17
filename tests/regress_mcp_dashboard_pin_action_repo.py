"""Run the carried dashboard regression against the current checkout."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Builds the UI bundle with dev.py, runs the dashboard pin-action-repo regression in Node against it, and prints a JSON pass/defect/error result.
# relates: [dev.py]
# owner: dev.py
# verified: 3c5a709b
# hash: 07366e0cc7b3252b0bc0ce651805eeb36400e1140ec1985d1a7683bccc27fa58

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    import dev

    try:
        out = dev.build_ui_bundle(root=ROOT, out=ROOT / ".clutch/scratch/mcp-dashboard-pin-action-repo.html")
        result = subprocess.run(
            ["node", str(ROOT / "tests/mcp_app_dashboard_pin_action_repo.js"), str(out)],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
        print(error, file=sys.stderr)
        print(json.dumps({"regression_result": "error"}))
        return 2
    if result.stdout:
        print(result.stdout, file=sys.stderr)
    if result.stderr:
        print(result.stderr, file=sys.stderr)
    print(json.dumps({"regression_result": "defect" if result.returncode else "pass"}))
    return 1 if result.returncode else 0


if __name__ == "__main__":
    sys.exit(main())
