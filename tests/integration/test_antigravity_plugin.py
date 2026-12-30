"""Packaged plugin assets agree with their production owners."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Checks that the packaged Antigravity plugin logo, skill kinds and tool names, and the host documentation match their production owners.
# relates: [clutch/antigravity.py, clutch/ask.py, clutch/mcp.py, tests/fakes.py]
# owner: engine
# verified: dfcc05e6
# hash: 28a1b253480950f9085f50a822a7a905566b0c0f8833647dee36b04108ba09fd

import re
from pathlib import Path

from clutch import antigravity, ask, mcp
from tests.fakes import FakeFileSystem

ROOT = Path(__file__).resolve().parents[2]


def test_logo_and_registered_tools():
    assert antigravity.DEFAULT_LOGO_PATH == ROOT / "clutch/assets/logo.png"
    logo = (ROOT / "clutch/assets/logo.png").read_bytes()
    assert logo == (ROOT / "assets/hatchling-512.png").read_bytes()
    assert not (ROOT / "clutch/assets/logo.svg").exists()
    fs = FakeFileSystem()
    fs.write(antigravity.DEFAULT_LOGO_PATH, logo)
    antigravity.install_plugin(plugin_dir=Path("/plugin"), fs=fs, logo_bytes=None, version_str="1")
    assert fs.read_bytes(Path("/plugin/assets/logo.png")) == logo
    assert set(re.findall(r"clutch_[a-z_]+", antigravity.PLUGIN_RULES)) == {"clutch_roadmap_fold", "clutch_impromptu_add", "clutch_open_dashboard"}
    assert set(re.findall(r"clutch_[a-z_]+", antigravity.PLUGIN_RULES)) <= set(mcp.TOOLS)
    for skill in antigravity.SKILLS.values():
        assert set(re.findall(r'kind: "([^"]+)"', skill)) <= set(ask.KINDS)
        assert set(re.findall(r"clutch_[a-z_]+", skill)) <= set(mcp.TOOLS)


def test_documentation():
    for path in ("clutch/docs/host-running.md", "clutch/docs/host-contract.md", "docs/how-clutch-works.md", "README.md"):
        text = (ROOT / path).read_text()
        assert "host antigravity" in text and "--workspace" in text and "host doctor" in text
