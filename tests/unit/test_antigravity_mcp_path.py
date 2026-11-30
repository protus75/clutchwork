"""PATH recording for installed Antigravity MCP configuration."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Tests that the Antigravity MCP config records the PATH env var: it is added when supplied, left out when absent or empty, and the value the CLI is given wins over the process PATH.
# relates: [clutch/__main__.py, clutch/antigravity.py, tests/fakes.py]
# owner: engine
# verified: b9709632
# hash: 71e58600bd04fb42b73cc240c1c711a5b2beaad0544fc3c25336c67f66f8cb25

import json

from clutch import __main__ as entry
from clutch import antigravity
from tests.fakes import FakeFileSystem


def test_mcp_config_path():
    assert antigravity.mcp_config("x", path="/a:/b")["mcpServers"]["clutchwork"]["env"] == {"PATH": "/a:/b"}


def test_mcp_config_absent_path():
    assert "env" not in antigravity.mcp_config("x")["mcpServers"]["clutchwork"]


def test_mcp_config_empty_path():
    assert "env" not in antigravity.mcp_config("x", path="")["mcpServers"]["clutchwork"]


def test_install_plugin_records_path(tmp_path):
    fs = FakeFileSystem()
    antigravity.install_plugin(plugin_dir=tmp_path, fs=fs, logo_bytes=b"logo", version_str="1", path="/a:/b")
    config = json.loads(fs.files[tmp_path / "mcp_config.json"])
    assert config["mcpServers"]["clutchwork"]["env"]["PATH"] == "/a:/b"


def test_main_records_supplied_environment_path(tmp_path, monkeypatch):
    fs = FakeFileSystem()
    fs.write(antigravity.DEFAULT_LOGO_PATH, b"logo")
    monkeypatch.setattr(entry, "LocalFileSystem", lambda: fs)
    monkeypatch.setenv("PATH", "/different")
    entry.main(["host", "antigravity", "--plugin-dir", str(tmp_path)], env={"HOME": str(tmp_path), "PATH": "/p:/q"})
    config = json.loads(fs.files[tmp_path / "mcp_config.json"])
    assert config["mcpServers"]["clutchwork"]["env"]["PATH"] == "/p:/q"
