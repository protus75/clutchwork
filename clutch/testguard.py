"""Guard unit-test phases against process and network IO."""

import os
import socket
import subprocess
from contextlib import ExitStack
from unittest.mock import patch

import pytest


class UnitIOBlocked(RuntimeError):
    """A unit test attempted process or network IO."""


def _block(name, seam):
    def blocked(*args, **kwargs):
        raise UnitIOBlocked(f"{name} is blocked in unit tests; inject the {seam} seam (or a fake) instead")

    return blocked


@pytest.hookimpl(wrapper=True)
def pytest_runtest_setup(item):
    with _guards():
        return (yield)


@pytest.hookimpl(wrapper=True)
def pytest_runtest_call(item):
    with _guards():
        return (yield)


@pytest.hookimpl(wrapper=True)
def pytest_runtest_teardown(item, nextitem):
    with _guards():
        return (yield)


def _guards():
    stack = ExitStack()
    for obj, name, label, seam in (
        (subprocess.Popen, "_execute_child", "subprocess.Popen._execute_child", "process-exec"),
        (os, "system", "os.system", "process-exec"),
        (os, "posix_spawn", "os.posix_spawn", "process-exec"),
        (os, "posix_spawnp", "os.posix_spawnp", "process-exec"),
        (socket.socket, "connect", "socket.socket.connect", "network"),
        (socket.socket, "connect_ex", "socket.socket.connect_ex", "network"),
        (socket.socket, "bind", "socket.socket.bind", "network"),
        (socket, "getaddrinfo", "socket.getaddrinfo", "network"),
    ):
        stack.enter_context(patch.object(obj, name, _block(label, seam)))
    return stack
