"""Run the carried dashboard regression against the current checkout."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Builds the UI bundle and runs the Node dashboard repo-switch/error regression script, printing a JSON pass/defect/error result and exit code.
# relates: [dev.py]
# owner: dev.py
# verified: 73a826be
# hash: 8de02216ef96ab42a9a3f18e131dde1c4e3fa18758e252333155db89cc48c52f

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    import dev

    try:
        out = dev.build_ui_bundle(root=ROOT, out=ROOT / ".clutch/scratch/mcp-dashboard-regression.html")
        result = subprocess.run(
            ["node", str(ROOT / "tests/mcp_app_dashboard_switch_errors.js"), str(out)],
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
