# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Tests that MCP snapshot calls share one in-flight run per key, run distinct keys at the same time, keep no cached result after a call finishes, and pass errors to all waiters so the next call retries.
# relates: [clutch/mcp.py]
# owner: clutch/mcp.py
# verified: 6a2c89a7
# hash: 30015a3d0776ff52034fc89106cd5eec744ee5879dda5c4b7a2765cf1f51bdd6
import threading
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

from clutch import mcp


def setup_server(tmp_path, monkeypatch):
    server = mcp.ClutchMCPServer(default_cwd=tmp_path)

    def checkout(repo):
        path = tmp_path / (repo or "one")
        cfg = SimpleNamespace(state_dir=tmp_path, snapshot_merged_limit=17, snapshot_resolved_box_limit=18, snapshot_steps_limit=19)
        return SimpleNamespace(repo=path, config=cfg, fs=SimpleNamespace(read_bytes=None, size=None)), str(path)

    monkeypatch.setattr(server, "checkout", checkout)
    return server


def call(server, name="clutch_app_snapshot", **args):
    return server.dispatch("tools/call", {"name": name, "arguments": args})


def start_waiter(server, pool, **args):
    # Signal only after the second caller has actually joined the flight.
    flight = next(iter(server._snapshots.values()))
    waiting = threading.Event()
    wait = flight["event"].wait

    def marked_wait():
        waiting.set()
        return wait()

    flight["event"].wait = marked_wait
    waiter = pool.submit(call, server, **args)
    if not waiting.wait(3):
        raise AssertionError("second caller did not join the in-flight snapshot")
    return waiter


def test_shared_flight_and_fresh_read(tmp_path, monkeypatch):
    server = setup_server(tmp_path, monkeypatch)
    started, release = threading.Event(), threading.Event()
    calls = []

    def snapshot(ctx, *, merged_limit, **kwargs):
        calls.append((ctx, merged_limit))
        started.set()
        if not release.wait(3):
            raise ValueError("snapshot timed out")
        return {"rows": [len(calls)]}

    monkeypatch.setattr(mcp.observe, "snapshot", snapshot)
    with ThreadPoolExecutor(max_workers=2) as pool:
        leader = pool.submit(call, server, "clutch_snapshot")
        if not started.wait(3):
            raise AssertionError("leader did not start")
        try:
            waiter = start_waiter(server, pool)
        finally:
            release.set()
        results = [leader.result(timeout=3), waiter.result(timeout=3)]
    # Wrong: execute both snapshots, return different results, or retain the completed result.
    assert [r["structuredContent"] for r in results] == [{"rows": [1]}, {"rows": [1]}]
    assert calls == [(str(tmp_path / "one"), 17)]
    assert call(server)["structuredContent"] == {"rows": [2]}
    assert calls == [(str(tmp_path / "one"), 17)] * 2


@pytest.mark.parametrize("second", [{"repo": "two"}, {"merged_limit": "all"}, {"resolved_box_limit": 4}, {"steps_limit": 5}])
def test_distinct_keys_run_concurrently(tmp_path, monkeypatch, second):
    server = setup_server(tmp_path, monkeypatch)
    barrier = threading.Barrier(2, timeout=3)
    calls = []

    def snapshot(ctx, *, merged_limit, **kwargs):
        calls.append((ctx, merged_limit))
        barrier.wait()
        return {"context": ctx, "limit": merged_limit}

    monkeypatch.setattr(mcp.observe, "snapshot", snapshot)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(call, server)
        other = pool.submit(call, server, **second)
        results = [first.result(timeout=5)["structuredContent"], other.result(timeout=5)["structuredContent"]]
    expected = [(str(tmp_path / "one"), 17), (str(tmp_path / second.get("repo", "one")), None if second.get("merged_limit") == "all" else 17)]
    # Wrong: serialize distinct keys, share a slot, or pass the wrong merged limit.
    assert sorted(calls, key=str) == sorted(expected, key=str)
    assert results == [{"context": ctx, "limit": limit} for ctx, limit in expected]


def test_error_wakes_waiter_and_next_call_retries(tmp_path, monkeypatch):
    server = setup_server(tmp_path, monkeypatch)
    started, release = threading.Event(), threading.Event()
    calls = []

    def snapshot(ctx, *, merged_limit, **kwargs):
        calls.append((ctx, merged_limit))
        if len(calls) == 1:
            started.set()
            if not release.wait(3):
                raise RuntimeError("snapshot timed out")
            raise ValueError("snapshot failed")
        return {"rows": ["recovered"]}

    monkeypatch.setattr(mcp.observe, "snapshot", snapshot)
    with ThreadPoolExecutor(max_workers=2) as pool:
        leader = pool.submit(call, server)
        if not started.wait(3):
            raise AssertionError("leader did not start")
        try:
            waiter = start_waiter(server, pool)
        finally:
            release.set()
        results = [leader.result(timeout=3), waiter.result(timeout=3)]
    # Wrong: lose the error, leave a waiter blocked, or retain the failed flight.
    assert [(r.get("isError"), r["structuredContent"]["message"]) for r in results] == [(True, "snapshot failed")] * 2
    assert call(server)["structuredContent"] == {"rows": ["recovered"]}
    assert calls == [(str(tmp_path / "one"), 17)] * 2
