"""Drive the bundled Documents panel from a checkout snapshot."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Integration test that drives the bundled dashboard Documents panel end to end. It runs doc status, render, and fold reject/accept through the MCP server, then checks the built UI bundle with a node script.
# relates: [dev.py, tests/unit/test_mcp_doc_tools.py]
# owner: engine
# verified: f0701a6d
# hash: 1faf3d2f0e5a02aeca822d0b5722a9b932d62f7523e843b33bdfd8fd6794ae8d

import json
import subprocess
from pathlib import Path

import dev
from tests.unit.test_mcp_doc_tools import BOOK, SOURCE, book, call, server_for

ROOT = Path(__file__).resolve().parents[2]


def test_dashboard_documents(tmp_path):
    folder = book(tmp_path)
    server = server_for(tmp_path, [])
    snap = server.dispatch("tools/call", dict(name="clutch_app_snapshot"))["structuredContent"]
    status = call(server, "status", paths=[str(folder / "docset.yaml")])["structuredContent"]["docsets"][0]
    html = call(server, "render", input=str(folder / "plan.md"), format="html")["structuredContent"]
    # Catch a snapshot without live drift or a render targeting the checkout root.
    assert ([d["state"] for d in status["derived"]], snap["docsets"]["items"][0]["canonicalRel"], html["output"]) == (["current", "stale", "diverged"], BOOK + "plan.md", str(folder / "plan.html"))
    results = []
    for action in ("reject", "accept"):
        proposal = call(server, "fold", action="fold", path=BOOK + "edited.md")["structuredContent"]
        path = Path(proposal["proposal_path"])
        call(server, "fold", action=action, path=str(path))
        results.append((path.exists(), (folder / "plan.md").read_text()))
    # Catch decisions that leave the proposal pending or write on reject.
    assert results == [(False, SOURCE), (False, "# Plan\nAccepted\n")]
    bundle = dev.build_ui_bundle(root=ROOT, out=tmp_path / "dashboard.html")
    subprocess.run(["node", str(ROOT / "tests/mcp_app_dashboard_docs.js"), str(bundle)], input=json.dumps(snap), text=True, check=True, timeout=20)
