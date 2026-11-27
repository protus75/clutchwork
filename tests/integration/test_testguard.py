"""Exercise the plugin in pytest sessions, including the xdist controller."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Runs the clutch.testguard pytest plugin in pytester sessions, including under xdist, to check that it blocks process and socket I/O in unit tests and enforces the unit-suite time budget.
# relates: [clutch/testguard.py, test-gate.toml]
# owner: clutch/testguard.py
# verified: 8cedb72b
# hash: 697ce68e5bbd422c6fc52ac24c6be4f386682daa1b350b6b67d656836a2e1ef4

import os
import socket
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.disk_io_skip

pytest_plugins = ["pytester"]
ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(autouse=True)
def inner_path(monkeypatch):
    monkeypatch.setenv("TESTGUARD_ELAPSED", "0")
    monkeypatch.setenv("PYTHONPATH", str(ROOT) + os.pathsep + os.environ.get("PYTHONPATH", ""))


def run(pytester, *args):
    return pytester.runpytest("-p", "clutch.testguard", "-o", "addopts=", *args)


def test_guarded_calls_and_asyncio(pytester):
    pytester.makepyfile("""
        import asyncio, os, socket, subprocess
        import pytest
        @pytest.mark.parametrize("action", [
            lambda: subprocess.run(["true"]),
            lambda: asyncio.run(asyncio.create_subprocess_exec("true")),
            lambda: os.system("true"),
            lambda: socket.socket().connect(("127.0.0.1", 9)),
            lambda: socket.getaddrinfo("localhost", 80),
            lambda: os.posix_spawn("/bin/true", ["true"], {}),
            lambda: os.posix_spawnp("true", ["true"], {}),
            lambda: socket.socket().connect_ex(("127.0.0.1", 9)),
            lambda: socket.socket().bind(("127.0.0.1", 0)),
        ])
        def test_blocked(action):
            action()
        def test_sleep():
            asyncio.run(asyncio.sleep(0))
    """)
    result = run(pytester)
    result.assert_outcomes(failed=9, passed=1)
    for i in range(9):
        section = result.stdout.str().split(f"test_blocked[<lambda>{i}]", 1)[1].splitlines()[1:]
        assert any("E       clutch.testguard.UnitIOBlocked:" in line for line in section[: next((j for j, line in enumerate(section) if line.startswith("________________")), len(section))])
    assert "seam (or a fake) instead" in result.stdout.str()
    assert "integration suite" not in result.stdout.str()


def test_setup_and_teardown(pytester):
    pytester.makepyfile("""
        import subprocess
        import pytest
        @pytest.fixture
        def before():
            subprocess.run(["true"])
            pytest.fail("setup process succeeded")
            yield
        @pytest.fixture
        def after():
            yield
            subprocess.run(["true"])
            pytest.fail("teardown process succeeded")
        def test_before(before): pass
        def test_after(after): pass
    """)
    result = run(pytester)
    result.assert_outcomes(passed=1, errors=2)
    output = result.stdout.str()
    assert "setup process succeeded" not in output
    assert "teardown process succeeded" not in output
    # pytest truncates the short-summary line to terminal width, so assert per ERROR section instead.
    sections = output.split("ERROR at ")[1:]
    assert len(sections) == 2 and all("clutch.testguard.UnitIOBlocked:" in section for section in sections)
    assert sections[0].startswith("setup of test_before") and sections[1].startswith("teardown of test_after")


def test_guards_are_phase_scoped(pytester):
    originals = (subprocess.Popen._execute_child, os.system, socket.socket.connect, socket.getaddrinfo)
    pytester.makeconftest("""
        import subprocess
        def pytest_configure(config):
            assert subprocess.run(["true"]).returncode == 0
    """)
    pytester.makepyfile("def test_pass(): pass")
    result = run(pytester)
    result.assert_outcomes(passed=1)
    assert (subprocess.Popen._execute_child, os.system, socket.socket.connect, socket.getaddrinfo) == originals


def test_ignores_gate_file(pytester):
    pytester.makefile(".toml", **{"test-gate": "invalid toml ["})
    pytester.makepyfile("def test_pass(): pass")
    assert run(pytester).ret == pytest.ExitCode.OK
