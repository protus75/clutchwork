# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Reproduction script showing that an interrupted non-atomic write of the MCP server's last-repo file leaves default_repo() empty; prints a defect or pass result.
# relates: [clutch/mcp.py, tests/config_helpers.py]
# owner: engine
# verified: f13e1fcc
# hash: ac6db236f040c16e4955f33a322416ddc8f1bae51878ff90cc6a1cc07ec807f6
import json
import sys
from pathlib import Path
from unittest.mock import patch

from clutch import mcp
from tests.config_helpers import VALID


def main():
    scratch = Path(__file__).resolve().parents[1] / ".clutch" / "scratch" / "mcp-atomic-repro"
    root = scratch / "repo"
    (root / "tickets").mkdir(parents=True, exist_ok=True)
    (root / "config.yaml").write_text(VALID)
    last = scratch / "last"
    last.write_text(str(root))
    server = mcp.ClutchMCPServer(default_cwd=scratch / "missing", last_repo_path=last, ui_state_path=scratch / "state", env={})
    original = Path.write_text
    observed = []

    def interrupted(path, data, *args, **kwargs):
        if path == last:
            original(path, "")
            observed.append(server.default_repo())
        return original(path, data, *args, **kwargs)

    with patch.object(Path, "write_text", interrupted):
        server.checkout(str(root))
    defect = observed == [None]
    print(json.dumps({"regression_result": "defect" if defect else "pass"}))
    return int(defect)


if __name__ == "__main__":
    sys.exit(main())
