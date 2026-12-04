"""Exercise stopped-engine MCP actions and the built dashboard."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Regression script checking that the MCP triage and retro tools start detached box/engine runs while the engine is stopped, and that the built dashboard bundle renders the stopped state.
# relates: [clutch/mcp.py, clutch/observe.py, clutch/runner.py, dev.py, tests/git_fake.py]
# owner: engine
# verified: bac1a4c7
# hash: a82307b955e3ea760e99190acc46f669cc1c5ad8ac88bde81b84d6904ba7e399

import json
import subprocess
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    import dev
    from clutch import mcp, observe, runner
    from tests.git_fake import GitFake

    @asynccontextmanager
    async def unlocked(*args, **kwargs):
        yield

    state = ROOT / ".clutch/scratch/regression-state"
    checkout = SimpleNamespace(config=SimpleNamespace(state_dir=state), fs=SimpleNamespace(read_bytes=None, size=None), repo=ROOT, git=GitFake(describe="instance"), clock=lambda: None)
    spawn = Mock(return_value=781)
    server = mcp.ClutchMCPServer(default_cwd=ROOT, env={}, spawn=spawn)
    try:
        with patch.object(server, "checkout", return_value=(checkout, None)), patch.object(runner, "_locked", unlocked), patch.object(observe, "lock_holder", return_value=None):
            for tool, verb, group, ids in [("clutch_box_triage", "triage", "box", ["box-a"]), ("clutch_engine_retro", "retro", "engine", [])]:
                spawn.reset_mock()
                result = server.dispatch("tools/call", {"name": tool, "arguments": {"ids": ids} if ids else {}})
                if (
                    result.get("structuredContent") != {"started": True, "pid": 781, "output": str(state / f"{verb}.out")}
                    or not spawn.called
                    or spawn.call_args.args[0] != [sys.executable, "-m", "clutch", group, verb, *ids]
                ):
                    print(json.dumps({"regression_result": "defect"}))
                    return 1
        out = dev.build_ui_bundle(root=ROOT, out=ROOT / ".clutch/scratch/mcp-stopped-regression.html")
        result = subprocess.run(["node", str(ROOT / "tests/mcp_app_dashboard_stopped.js"), str(out)], capture_output=True, text=True, timeout=20, check=False)
        if result.returncode:
            print(result.stderr, file=sys.stderr)
        print(json.dumps({"regression_result": "defect" if result.returncode else "pass"}))
        return 1 if result.returncode else 0
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
        print(error, file=sys.stderr)
        print(json.dumps({"regression_result": "error"}))
        return 2


if __name__ == "__main__":
    sys.exit(main())
